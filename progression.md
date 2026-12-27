# Development Progress

Use this file for concise development history and handoff state. Detailed technical decisions belong in `docs/adr/`; unresolved work belongs in [questions_open_topics.md](questions_open_topics.md).

## Current State

- **Last updated:** 2026-12-27
- **Local beta 0.5.0b11 (2026-12-27)** Built from `main` at `e2a3e83`, with everything since 0.5.0b10: the H-alpha blend, photo formats, *Auto color*, *Straighten* and the projection names. Not run or tested as a package at the owner's request, and not published. `main` is pushed. The notes below that say "not pushed" or "in no beta" are older. [Entry](#2026-12-27-local-beta-050b11)
- **Composition tools and smaller photo exports (2026-12-27)** *Straighten*, *Shift* and `project set-view` are merged into the local `main`. The export window has *Size* and *Smooth downsizing*. Not pushed and in no beta. [Straighten](#2026-12-27---straighten-perspective-shift-and-set-view-r4c-branch-r4c-composition), [exports](#2026-12-27---size-and-smooth-downsizing-of-photo-exports-q-087)
- **Plain projection names and a suggestion (2026-12-27)** Merged into the local `main`, not pushed and in no beta. [Entry](#2026-12-27---plain-projection-names-and-a-suggestion-branch-projection-names)
- **Fit of a fixed grid after a projection change (2026-12-27)** Merged into the local `main`, not pushed and in no beta. [Entry](#2026-12-27---fit-a-fixed-grid-after-a-projection-change-branch-fit-grid)
- **Color and framing of the panorama (2026-12-27)** Merged into the local `main`, not pushed and in no beta. *Auto color* is on in new projects and *Neutral shadows* in the window and the CLI; *Temperature* and *Tint* start at 0. Auto Frame limits the stretch of Mercator and Panini, and the preview shows the export frame. [Entry](#2026-12-27---color-defaults-and-the-merge-of-both-branches-q-085-q-086)
- **CPU export in four processes (2026-12-27)** Merged into the local `main`, not pushed and in no beta. Off by default since the setting *Partitioned CPU Export* was added. With it, a full `panaroma1` export takes 62 to 73 s instead of 79 s at best and gives the same file. [Entry](#2026-12-27---large-cpu-exports-in-four-processes)
- **Photo export formats (2026-12-27)** Photos export as TIFF, PNG, JPEG or FITS with a choice of bit depth, alpha channel and JPEG quality. The FITS file holds the linear data, layers and the toned picture. Merged into the local `main` (`44a21bf`), not pushed and in no beta. [Entry](#2026-12-27---photo-export-formats)
- **Local beta 0.5.0b10 (2026-12-26)** Built from the local `main` at `568dada`, not pushed or published. It has the faster export, the optional GPU export, and the ground tone of the preview in every *Sky + Ground* export. [Entry](#2026-12-26---local-beta-050b10)
- **Acceleration, rest of stages 2 and 4 (2026-12-26)** Merged into the local `main` (`a76c39f`), not pushed. An export of `panaroma1` takes 83 s instead of 246 s on the CPU, and 35 s with the GPU, which is off by default. Exports of *Sky + Ground* now have the ground tone of the preview, so they change. The owner decides on the GPU export ([Q-083](questions_open_topics.md#q-083---gpu-export-tolerance-and-default)). [Entry](#2026-12-26---acceleration-rest-of-stages-2-and-4-q-081-q-082-q-083)
- **Local beta 0.5.0b9 (2026-12-26)** Built from the local `main` at `0dd5e75`, not pushed or published. It fixes four defects of 0.5.0b8: the dark box after zooming in, the broken picture without *Vignetting*, the overlays when zoomed out, and the panel list without a scroll bar. [Entry](#2026-12-26---local-beta-050b9)
- **Acceleration stages 2 to 4 (2026-12-26)** Merged into the local `main` with stage 1 (`2335bd7`), not pushed. Local beta 0.5.0b8 is built from the same code. [Beta entry](#2026-12-26---local-beta-050b8) Align of `panaroma1` with the star catalog takes 70 s instead of 200 s, a second one 50 s. Without a GPU the *Composition* overview takes 14 s instead of about 257 s. Pan and zoom hold 33 ms in both projections and layers. Stage 4 is closed without GPU compute (owner decision). [Entry](#2026-12-26---acceleration-stages-2-to-4-q-081-q-082)
- **Acceleration stage 1 (2026-12-26)** All tasks are done and merged into the local `main` with stages 2 to 4, not pushed. Local beta 0.5.0b7 was built from stage 1 alone. [Beta entry](#2026-12-26---local-beta-050b7) Turning the sky on `panaroma1` takes 8.6 s (54 s before) and is never blank, and the view no longer changes the ground brightness. [Entry](#2026-12-26---ground-tone-preview-process-and-acceptance-of-stage-1-q-081-q-082)
- **Beta 0.5.0b6 (2026-12-25)** Published with the preview window, panel picture, focal length and Renew Automatic Masks changes. [Entry](#2026-12-25---beta-050b6-published)
- **Builds kept (2026-12-26)** Only the three newest versions stay in `dist/`: 0.5.0b8, b9 and b10. Older ones, old branches and build worktrees were deleted. [Entry](#2026-12-25---old-builds-and-branches-removed)
- **Preview window and panel pictures (2026-12-25)** The window no longer closes and reopens at the first GPU preview, and every panel of a reopened project gets its picture. In beta 0.5.0b6. [Entry](#2026-12-25---preview-window-and-panel-pictures)
- **Finished panorama as a reference, and stacking (2026-12-25)** The owner approved the design for placing frames on a finished panorama and blending H-alpha into it, stage R11. The spike R11.0 supports the approach: eight of ten exports were placed from their stars alone ([entry](#2026-12-25---panorama-spike-r110-q-079)). The H-alpha part was revised on 2026-12-27 after a trial on a real set. The owner approved it as the next stage, first in ordinary mosaic projects, with its [plan](#2026-12-27---plan-for-the-h-alpha-blend-q-079-q-088-q-089). It is implemented, measured on real data and in local beta 0.5.0b11. The star limit is missed against one of the color stacks ([Q-092](questions_open_topics.md#q-092---h-alpha-frames-drift-from-the-color-frames-toward-their-edges)), and files of the desktop and the CLI differ slightly through the shadow level. ([Acceptance](#2026-12-27-acceptance-of-the-h-alpha-blend-task-9-of-r112a)). Stacking has an approved [design](docs/superpowers/specs/2026-12-27-stacking-design.md) and no code yet ([Q-080](questions_open_topics.md#q-080---stacking-support)). [Entry](#2026-12-25---starligner-review-and-panorama-reference-draft-q-079-q-080)
- **Wrong focal lengths and unlinked panels (Q-071 items 4 and 6, 2026-12-25)** Align corrects a wrong focal length from the stars and places wide sky panels that no star link reaches. In beta 0.5.0b6. [Entry](#2026-12-25---wrong-focal-lengths-and-unlinked-panels-q-071)
- **Small open items (2026-12-25)** Q-041, Q-042, Q-057 and the catalog folder of Q-071 are done and merged into `main` locally; the BXT default is measured on `pano16` (Q-072). [Entry](#2026-12-25---small-open-items-q-041-q-042-q-057-q-071)
- **Ghosted trees (Q-078, 2026-12-24)** *Sky + Ground* now works on `panaroma1` and shows single trees without sky patches above them; merged into `main` and in beta 0.5.0b5. [Entry](#2026-12-24---ghosted-trees-on-panaroma1-q-078), [patches](#2026-12-24---sky-patches-above-the-crowns-q-078)
- **Latest beta: 0.5.0b5 (2026-12-25)** adds the *Sky + Ground* fixes for large sets (Q-078) and masks for panels whose ground the desktop missed. 0.5.0b4 was built but not published. [Entry](#2026-12-25---beta-050b5-published)
- **Beta 0.5.0b3 (2026-12-24)** adds the tonal solve with a curve per channel (Q-075), the background relink of RAW panels and the Q-076 fix. [Entry](#2026-12-24---beta-050b3-published)
- **Camera RAW import, beta 0.5.0b2 (2026-12-23)** RAW files work as panels in the CLI and the desktop, with a project-wide white balance (manifest version 22). Merged into `main` (`d797a05`) and published as a pre-release, [0.5.0b1](https://github.com/Batu-98/AstroMosaic/releases/tag/v0.5.0b1) (tag `v0.5.0b1` on `fd4328d`); 0.4.0 stays Latest. Two subagents reviewed the RAW code; the fixes are in [0.5.0b2](https://github.com/Batu-98/AstroMosaic/releases/tag/v0.5.0b2) (tag `v0.5.0b2` on `76a0344`, merged as `e2eb87a`). Open: the owner's comparison by eye. [Entry](#2026-12-23---camera-raw-in-the-desktop-white-balance-and-beta-050b1-tasks-6-8)
- **Beta 0.4.1b1 (2026-12-23)** Local build of `ac332c3` with the Q-074 summit fix and BXT sharpening at 0.25 by default, verified in source and package. The R5b multiband spike showed no seam gain over Feather, so the owner shelved it. The remaining panel pattern was measured and partly explained. Next: camera RAW import, whose [design](docs/superpowers/specs/2026-12-23-raw-import-design.md) and [implementation plan](docs/superpowers/plans/2026-12-23-raw-import.md) are approved; work runs on branch `raw-import`. Tasks 1-5 are done: RAW files work from the CLI through alignment to export, on both real sets. See [Q-075](questions_open_topics.md#q-075---r5b-multiband-against-the-remaining-panel-pattern). GitHub Actions is on again. [Entry](#2026-12-23---owner-decisions-actions-and-beta-041b1)
- **R9 done (2026-12-22)** RC Astro panel enhancement (R9.1–R9.6) passes its `pano16` acceptance, including bit-identical desktop and CLI exports, and is merged into `main`. [Release 0.4.0](https://github.com/Batu-98/AstroMosaic/releases/tag/v0.4.0) is published (tag `v0.4.0` on `b220803`). The owner settled the NXT and BXT defaults and kept NXT off the export on 2026-12-23 ([Q-072](questions_open_topics.md#q-072---r9-rc-astro-enhancement-open-items)). The pale rim along the ridge ([Q-073](questions_open_topics.md#q-073---pale-rim-along-the-ridge-at-the-sky-ground-stitch-edge)) is fixed, merged into `main` and in 0.4.0. The flat-cut summit caps ([Q-074](questions_open_topics.md#q-074---sky-and-rock-mislabelled-beyond-the-refinement-band)) are fixed and in 0.4.1b1.
- **Nightscape stages (2026-12-09)** SG S1-S5 merged into `main`. R6a (guided workflow) and R6b (manual control points, lens groups; [ADR-0042](docs/adr/0042-manual-control-points.md)) are implemented and pass the source suite on branch `claude/project-thread-po4skt`; R7 (real-data acceptance, beta 46, 0.1.0 release records) is next. [R6b entry](#2026-12-09---r6a-closed-r6b-implemented)
- **Active baseline:** Architecture plan revision 4.0 reorients the product toward nightscape mosaics with stages R0–R7 ([ADR-0034](docs/adr/0034-nightscape-product-reorientation.md), [reorientation plan](docs/core_base_update.md)). Revision 3.12 added [Phase 7 delivery stages](astro_mosaic_python_first_architecture_en.md#105-phase-7-delivery-stages). [ADR-0023](docs/adr/0023-terrain-control-point-registration.md) records the translation and similarity decision. [ADR-0017](docs/adr/0017-astap-first-validated-solving.md) records the solver policy. See [ADR-0003](docs/adr/0003-windows-first-platform-scope.md) for Windows scope, [ADR-0006](docs/adr/0006-dual-fits-and-tiff-workflow.md) for formats, and [ADR-0007](docs/adr/0007-sky-and-foreground-mosaics.md) for mixed panels.
- **Current stage** Phase 10 completed for the local Windows beta 31 handoff. The desktop verified dedicated views, workspace restore, panel selection, solve feedback, actual-size preview, detector outlines and export review. Phase 9 completed with history and worker replay in beta 20. Phase 8 closed with the locally verified photo workflow in beta 15. [Phase 10 verification](docs/phase-10.md#10h-local-windows-results) · [Phase 9 acceptance](docs/phase-9.md#9d-windows-acceptance-results) · [Phase 8 closure](docs/phase-8.md#phase-8-closure)
- **Planned next phase** R1 (fast render core) and R2 (panel graph) are in progress. R3 (placement, bundle adjustment and camera-model rendering) has the relative bundle adjustment, a saved alignment solution (manifest version 11, `align --save`) camera-model rendering of aligned projects, catalog anchors with a consistency check (sky WCS for anchored frames), whole-field catalog matching with catalog terms in the bundle adjustment, and derived TAN-SIP WCS files (`project export-wcs`). Test1 merges with both panels anchored, and full-resolution exports meet the time and memory targets (Test1 6.9 s warm, 12 panels 27.6 s); the desktop check passed, the desktop has an Align action, blind anchor solves run in parallel (Test1 aligns in 25 s), and an unanchored `panaroma1` run merges all 23 panels, and the verified beta 37 build carries the Align action. R3 is complete apart from the altitude report (Q-049). R4a (GPU mosaic viewer) is complete (2026-12-02): the desktop viewport composites photo and linear sky previews on the GPU from the first proxy, pages in finer levels within the VRAM budget, matches the CPU display, and shows GPU texture memory against its budget ([ADR-0039](docs/adr/0039-gpu-mosaic-viewer.md)). The `t2` acceptance run met the time, coverage, coordinate, value and memory criteria from source, and the owner accepted the packaged beta 39 view on `t2`. R4b (projections and live camera-model shaders) has started: stereographic, equirectangular, cylindrical equal-area and Mercator sky grids render, export and save (manifest version 12), and Auto Frame puts cylindrical grids on the panels' pan axis so the horizon is level (Q-051). Panini grids render and export without a celestial WCS. Sky grids store rows top-down since Q-052, so previews, TIFF and XISF exports are north-up like the photos, and FITS exports keep the bottom-up order (manifest version 13 for crops). R4c (perspective and composition controls: plain drag for yaw, pitch and roll, typed values, rulers and guides, Straighten from marked lines, perspective shift) is planned after R4b and can run beside R5. R5 is split into R5a (joint tonal solve) and R5b (seams and blending). R5a is in progress (2026-12-04): aligned projects with *Standard* brightness get a joint tonal correction in previews and exports, with gains from green star flux pairs and offsets, gradients and vignetting from sky-only overlap samples; offsets and gradients apply only to the estimated sky. The R4a GPU mosaic viewer starts after R3. Since 2026-11-29 a working product comes ahead of scientific gates: star-linked panels are placed without their own catalog solve, and the targets are relaxed ([ADR-0034 decision 9](docs/adr/0034-nightscape-product-reorientation.md)). Since 2026-12-04 the denoised five-panel Sony set `pano16-denoise` is the master test set, `pano16` its raw source and `panaroma1` the reserve ([regression set](docs/regression-set.md)). Stage SG (sky and ground layers) has started: S1 (modes, panel roles and automatic two-label sky masks) is merged into `main`. S3 (two-layer composition, GPU compositor and layer views) is merged into `main` (2026-12-05) and the owner accepted the `pano16-denoise` render; open items in Q-060. S4 (layered GPU viewport, ground offset drag, typed offset and EV, `set-ground-offset`) is merged into `main` (2026-12-06, beta 43); the owner accepted the 2.59x composition export ratio (Q-060). S2 (ground stitch) is merged into `main`: on `pano16-denoise` every adjacent pair links on ground with the sky solution unchanged, and the held-out residual is 11.6 px P95. Q-055 is closed and the 1.5 px target dropped (reported number only). Phase 11 is superseded. [Reorientation plan](docs/core_base_update.md) · [Earlier Phase 11 plan](docs/phase-11.md)
- **Available artifacts** The local desktop and console beta 45 are in `dist/AstroMosaic-0.1.0b45-windows-x64/` and `dist/astromosaic-cli-0.1.0b45-windows-x64/` (live ground drag without a native detail over it, ground keeps gains and vignetting only, desktop composition photo export). Beta 44 (Sky + Ground composition controls), beta 43 (SG S4: layered GPU viewport, ground layer drag, typed offset and EV, `set-ground-offset`) and beta 42 (R4c plain drags, typed yaw, pitch and roll, rulers and guides) are kept beside it; beta 41 (R5a tonal solve and R5b feather blending) and beta 40 are kept beside them. Beta 39: The packaged desktop check passes with CPU and OpenGL and shows the GPU mosaic scene active, and the owner checked the GPU view on `t2`. Each folder includes its runtime and build record. [Release guide](docs/windows-release.md#verification-status)
- **8C implementation and verification** Manifest version 10 saves photo profile, exposure and brightness choices. The copied desktop CPU and OpenGL paths and console matched on the mixed ICC control. The full original photo and nine scientific products matched their references. The source suite passed 248 checks with two offscreen OpenGL skips. Native preview, export, Ruff, scoped mypy and Poetry lock validation passed. [8C results](docs/phase-8.md#8c-local-windows-package-results)
- **Version control** The release candidate is `0.1.0` on branch `claude/project-thread-c6doev` (PRs 2, 4 and 3 merged on `main` of 2026-12-08). Draft notes: [0.1.0 release notes](docs/releases/0.1.0.md). Release 0.1.0 is `32ddaa8`. Annotated tag `v0.1.0b16` identifies the latest tagged GitHub pre-release. [Beta 16 pre-release](https://github.com/Batu-98/AstroMosaic/releases/tag/v0.1.0b16)
- **8D checkpoint** Beta 15 verified the Standard stellar gain check. Six wide-dither NIRCam F200W exposures matched the archive's detector science, masks and two variance planes exactly. One flat application reduced the final aperture P95 on all four overlaps with a fitted exposure scale. Each had three to seven final apertures. The F150W reference still replays byte for byte. [8D Standard results](docs/phase-8d.md#standard-local-windows-results) · [F200W results](docs/phase-8d.md#nircam-f200w-large-dither-flat-reference)
- **8D Advanced evidence** The linked-offset bound ruled out the plane margin at unity gain on 125 of the 216 SDSS M2 sky-only RGB cycles. The Bath M51 intake passed 13 of 24 strict catalog solves. The three accepted red exposures missed the 0.5 px native geometry gate at 1.036–1.243 px P95. The positive full-scene RGB case remains open. [Linked offset results](docs/phase-8d.md#linked-additive-correction-limits) · [M51 geometry intake](docs/phase-8d.md#bath-m51-geometry-intake)
- **Public test data** Five sources provide 389 independent exposures, 22 calibration files and seven integrated masters. The library includes native 20 mm and 35 mm linear TIFFs and the multi-session MOANA Lagoon mosaic. Original hashes, credits, reproducible preparation and local intake results are recorded. [Public observation library](docs/public-test-data.md)
- **8D public RGB observations** The Lagoon Standard and M33 stellar-veto reports replayed byte for byte. The new Pleiades network passed final native geometry at 0.135–0.149 px. Its linked spatial variation stayed within 1.48 times the RGB color floor across all five groups. The fixed-gain plane missed the improvement margin and the free-gain fits lacked rank. [Pleiades results](docs/phase-8d.md#independent-pleiades-spatial-background-screen)
- **8D independent Lagoon 300 s observations** Four stacks from 35 disjoint lights supply a geometry-qualified triplet at 0.137–0.250 px P95. All four Advanced fits have sufficient rank. Standard passes the stellar guard and reduces the final mean RGB P95 by 13.80% versus Off. Every Advanced variant scores higher than Standard. The final masks and replay agree. [Long-exposure Lagoon results](docs/phase-8d.md#separate-300-s-lagoon-observations)
- **8D Bat and Wing screen** Five independent 60 s RGB stacks supply ten selection-geometry links at 0.104–0.162 native px P95. The largest shared span is 1.064 times the color floor. No triplet meets the coherence requirement on two links. The selection-only diagnostic retains Off on the best rejected triplet, and the final reserve stays sealed. The five TIFFs, selection report and three controls replay exactly. [Bat and Wing results](docs/phase-8d.md#independent-bat-and-wing-selection-screen)
- **8D ZTF and M51 archive intake** ZTF fields 730 and 768 provide 18 frozen exposure IDs. Repeated HTTP 503 leaves five of 36 products. The four independent ACS M51 panels give at most 96 of 128 required selection samples and zero usable native geometry links. The HST panels and selection replay exactly in reversed order. Final blocks stay sealed. [Archive intake and fallback](docs/phase-8d.md#ztf-archive-intake-and-hst-m51-fallback)
- **8D recovered ZTF network** All 36 products for the 18 frozen exposures are available. Retaining source-detection mask bits restores all 15 geometry links at 0.051–0.088 native px P95. The strongest shared RGB variation is 0.180 times the color floor. The rejected triplet retains Standard on selection, and the final reserve stays sealed. The corrected preparation and reversed-order reports replay exactly. [ZTF source comparison](docs/phase-8d.md#recovered-ztf-north-america-nebula-network)
- **8D Orion OSC screen** Four broadband pointings supply four overlap links at 0.098–0.138 native px P95 after catalog astrometry. The best supported spatial-to-color ratio is 0.620 and the flat-bias check reaches 0.708. Standard leads on selection and final blocks remain reserved. Reversed-order preparation and comparison replay exactly. [Orion evidence](docs/phase-8d.md#orion-simultaneous-broadband-rgb-screen)
- **8D Elephant Trunk intake** The observer's capture record supports broadband OSC. Across 120 flats and 120 short darks, the nearest temperature match is 9.1 °C apart. The candidate remains at calibration intake and both scoring reserves stay closed. The independent retrieval matches both audit receipts. [Elephant Trunk evidence](docs/phase-8d.md#elephant-trunk-broadband-and-calibration-intake)
- **8D public broadband archive search** Nine 3AM and MILAN observing ZIPs contain 4,677 FITS images and zero named calibration companions. Broadband M31 is a single light folder. The tested MILAN sessions lack optical flat-field provenance. The independent archive audit replays exactly, and scoring remains closed. [Public archive evidence](docs/phase-8d.md#public-broadband-calibration-archive-search)
- **8D GROND RGB selection** The calibrated 2XMMJ1745-2902 triplet passes relative r′ geometry and all six cross-channel checks. Its three selection spatial-to-color ratios are 0.609, 0.374 and 0.491. Each link has a negative channel-pair correlation. Standard leads under the frozen margins, zero links meet coherence admission, and the final reserve stays sealed. Registered images, masks and selection reports replay exactly in reverse order. [GROND evidence](docs/phase-8d.md#grond-rgb-coherence-and-selection)
- **8D Canon Whirlpool OSC selection** The same-session triplet passes all three relative links at 0.429–0.479 native px P95. All RGB channel-pair correlations are positive, with spatial-to-color ratios of 0.980, 0.999 and 0.611. Standard leads on selection and the final reserve stays sealed. The independent reverse replay matches calibrated RGB, masks and reports. [Canon evidence](docs/phase-8d.md#same-session-canon-whirlpool-osc-screen)
- **8D Jellyfish ISO 100 calibration** The full 45-header Jellyfish inventory and five companion archives supply zero ISO 100 bias or dark matches. The 17 ISO 100 flats are 2.5 s at 21–22 °C. All 132 distinct calibration headers, byte ranges and the project descriptor replay exactly. RGB selection remains closed. [Jellyfish evidence](docs/phase-8d.md#jellyfish-iso-100-calibration-audit)
- **8D Jellyfish shielded pedestal** Across all 17 ISO 100 flats, the disjoint masked strips agree to 0.386 DN P95. The same-frame phase estimator leads the held-strip comparison at 0.959 DN P95. G1 varies by 1.021 DN between frames. The other phases vary by at most 0.156 DN. The warm active-area additive term remains unverified and both RGB reserves stay sealed. [Pedestal evidence](docs/phase-8d.md#jellyfish-shielded-pedestal-repeatability)
- **8D Jellyfish active-area fit** The free-intercept prediction lowers the reserved flat mean P95 from 9.667 to 7.484 DN. Independent training-half intercept maps differ by 492–920 DN at P95. The full-training and reserve maps share spatial structure and differ by 105–200 DN. The absolute additive correction remains unresolved and RGB reserves stay sealed. The independent reverse replay matches the two receipts. [Flat leverage evidence](docs/phase-8d.md#jellyfish-active-area-additive-identifiability)
- **8D Jellyfish zero-light search** All 677 remaining CR2s across the six public archives match the original camera body and have ISO 640, 800 or 1600. Across 809 distinct CR2s, the 17 illuminated flats alone match the full capture settings. The reversed archive replay agrees and both RGB reserves stay sealed. [Archive and local results](docs/phase-8d.md#jellyfish-same-detector-zero-light-search)
- **8D SkyMapper intake** Nine independent Rho Ophiuchi exposures supply three linear RGB panels from native SkyMapper DR4 CCDs. Zero links qualify on native stellar geometry, and the strongest shared spatial variation is 0.0400 times the RGB color floor. Numeric selection, stable source headers and decoded arrays reproduce. Final blocks stay sealed. [SkyMapper evidence](docs/phase-8d.md#skymapper-rho-ophiuchi-selection-screen)
- **8D CFHT MegaCam M13** Nine short Elixir exposures provide three CCD 12 links at 0.270–0.331 native px P95 after a training-only affine refinement. The strongest RGB spatial-to-color ratio is 1.712. Advanced offset improves selection mean P95 by 1.202%, below both thresholds. Off ties Standard and final blocks stay sealed. Independent reverse replay verifies. [CFHT results](docs/phase-8d.md#cfht-megacam-m13-short-exposure-selection)
- **8D completion checkpoint** Both M13 CCDs now cover all five dither groups. Nineteen of 20 geometry links pass and zero qualify on RGB coherence. The matched visible red flat yields seven selection memberships crossing 2% and zero crossing 3%. Both NIRCam references, 259 source tests, six documented skips, Ruff and Poetry verify. Advanced, visible optics and portable acceptance remain open. [Closure evidence](docs/phase-8d.md#phase-8d-completion-evidence)
- **8D wide-field observations** The prior masked SIP WCS solutions passed catalog holdouts at both focal lengths. A centroid blend selected on the 35 mm training and selection sample failed to improve the larger held-out overlaps under fixed WCS. Its training-only refits failed the overall Gaia limit on two frames at each focal length. Only the 35 mm 2–3 SEP control passed 0.5 px on the primary stars. No pair passed on both holdouts. [Centroid validation](docs/phase-8d.md#nightscape-validation-of-elongated-star-centers)
- **8D visible flat evidence** MOANA's RGB masters have unresolved bias provenance. Three documented HST F606W dithers preserve native coverage and qualify two overlaps at 0.072 and 0.106 px. Once-applied absolute aperture P95 is 2.784% and 4.484% on those overlaps. F606W supplies one supported test star crossing at least 2% response. [Visible flat results](docs/phase-8d.md#visible-band-flat-field-validation)
- **8D visible RAW follow-up** Three 47 Tuc F438W dithers supply 44 and 15 distinct reserved stars across 2% and 3% measured response. A CALWF3 bias- and dark-corrected RAW replay matches the archive's Once samples within tolerance on all 50,225,160 valid pixels. Final native geometry passes at 0.054–0.086 px, with identical coverage in all modes. On the strongest link, the five reserved ≥3% stars with S/N ≥ 300 reach 0.666% Once P95. The complete held-out samples reach 3.887%–7.062%, above 1%. [F438W results](docs/phase-8d.md#f438w-wide-dithers-from-raw)
- **8D F438W CTE follow-up** The three RAW-derived Once images match all 50,187,153 valid FLC samples within tolerance. The 122 reserved memberships from 102 stars use common valid support. Pooled Once P95 changes from 6.664% to 6.619% with CTE and every pair exceeds 1%. The largest corrected-centroid geometry P95 is 0.109 px. Fainter stars show larger corrections and the residual tails have weak transfer-distance associations. The replay reproduced the measurements, masks and CTE detector planes. [F438W CTE results](docs/phase-8d.md#f438w-pixel-cte-follow-up)
- **8D independent F606W flat evidence** Four LMC dithers and a same-configuration 47 Tuc repeat match all 100,351,695 valid FLC samples after one flat division. All six LMC overlaps meet native geometry at 0.052–0.093 px P95. The complete test Once P95 of 1.464%–7.792% misses 1% on every overlap. The repeat has 0.166% median response change and 1.871% Once flux P95. Coverage stays identical across modes. [Independent F606W results](docs/phase-8d.md#independent-lmc-f606w-flat-replay)
- **8D independent F606W repeatability** Three 348 s GO-12379 FLCs pass both native geometry directions at 0.019–0.035 px P95. Selection retains the 10 px annulus median. Across 95–102 test stars in 42–43 blocks per link, full-sample flux P95 is 3.952%–5.107%, above 1%. [F606W repeatability](docs/phase-8d.md#independent-f606w-repeatability-control)
- **8D F606W profile follow-up** Three newly frozen Visit 07 exposures give 78–92 test stars per link in 42–45 blocks. Both native geometry directions pass at 0.017–0.026 px. Selection retains 10 px, with test P95 of 2.350%–4.337%. The 3–10 px neighbor-axis wing asymmetry is the strongest measured correlate of the absolute 10 px error (Spearman ρ 0.539, 95% sky-block interval 0.408–0.644). [F606W profile and holdout](docs/phase-8d.md#f606w-aperture-profile-repeatability)
- **8D F606W native residuals** The opened `obq` peak does not recur at the separate sky and detector positions in three other visits. The independent test has 62 stars across 34 blocks. Both geometry directions pass at 0.049–0.063 px, while each full-test flux P95 is 4.680%–6.049%. A fresh star's residual includes an exposure-local peak and a distributed wing contribution. [Native results and rerun](docs/phase-8d.md#native-residual-follow-up)
- **8D F606W local PSF** Three short, independent FLCs give 117 held-out memberships. The training-only PSF predicts 3–5 px changes on two links. No overlap supports the 5–10 px ring and the inner gains outside the 3 × 3 patches have intervals spanning zero. The three 10 px P95 values are 1.752%–2.403% with geometry qualified. [Local PSF experiment](docs/phase-8d.md#independent-local-f606w-psf-test)
- **8D F606W within-pixel PSF** A fresh four-exposure group supplies 357 test memberships. Local x/y slopes raise 5–10 px mean absolute prediction error against both comparisons on all six links. Each link has 4–8 well-signed stars, below ten. The unchanged 10 px aperture P95 is 2.455%–6.828% with geometry qualified. [Within-pixel PSF experiment](docs/phase-8d.md#independent-f606w-within-pixel-psf-test)
- **8D F606W half-pixel intake** The GO-11680 610 s pair verifies both axes at median fractions 0.570 and 0.543 px. The blind common-pixel and donor checks leave no admissible test stars. [Two-axis archive screen](docs/phase-8d.md#f606w-two-axis-half-pixel-archive-screen)
- **8D F606W richer-field follow-up** None of 109 new links meets the joint half-pixel gate. The M5 nominal pair has seven of 206 matches in range on both axes with about 0.90° field rotation. [Richer-field intake and diagnosis](docs/phase-8d.md#richer-field-f606w-follow-up)
- **8D F606W compact same-visit screen** Two of 18 new planned links measure half-pixel shifts in both axes with verified guiding. Each GO-16361 link supplies one fresh UVIS1 match and zero eligible test stars. [Compact dither screen](docs/phase-8d.md#compact-same-visit-f606w-dither-screen)
- **8D F606W stellar field preflight** Seven new links in the targeted 99-visit intake lack a shutter-A command in both half-pixel intervals. The NGC 1835 preflight supplies zero reciprocal and precision-qualified stars in the two same-acquisition 408 s shutter-A exposures. [Stellar field preflight](docs/phase-8d.md#same-orbit-f606w-stellar-field-preflight)
- **8D F606W M5 acquisition** No public M5 visit supplies two long shutter-A FLCs at the required positions. The Visit 13 pointing diagnostic reaches both measured phase limits with 138/270 matches, using one B and one A exposure. A four-exposure worksheet covers both starting blades. [M5 acquisition evidence](docs/phase-8d.md#m5-f606w-acquisition-check)
- **8D F606W M5 APT feasibility** Four 350 s exposures fit in one non-interruptible local orbit with zero overruns. Visit Planner returns three potential visibility windows. Guide-star selection and observing allocation remain pending. [APT feasibility](docs/phase-8d.md#m5-apt-feasibility-check)
- **Phase 9 handoff** The 100-step and 8 MiB retention limits are verified, and Q-032 is resolved. Public Windows distribution still depends on clean-machine acceptance and native redistribution review. [History measurements](docs/phase-9.md#9c-worker-and-retention-verification) · [Distribution tracking](questions_open_topics.md#q-005---application-licensing-and-distribution-model)
- **Open dependencies:** Q-003 tracks reference data and frozen criteria. Q-010 tracks real-scene diagnostics and the proposed terrain models. Q-016 tracks astrometry. Q-005, Q-009 and Q-020 track distribution and format work. Q-008 tracks deferred platforms and Q-011 deferred visual fill. Resolved Q-022 and Q-023 record the Windows lifecycle and ZEA results.

## Phase Overview

The table is a status summary, not a replacement for the full exit gates in Section 10 of the active architecture. Update it when evidence changes. Keep partial or unavailable validation visible.

| Phase | Status | Required exit evidence |
| --- | --- | --- |
| Preparation | Complete | Agent instructions, English documentation, tracking conventions, active-plan identification, and next task established. |
| 0 - Compatibility and scope | Complete | Locked environment, initial fixtures/contracts, solver and PySide float-texture experiments, packaged skeleton, and a small job verified on Windows 11 x64. |
| 1 - Headless reference | Complete | Correct two-panel FITS geometry, values, and coverage, independent reopening, bounded access, and a Qt-free CLI. The deferred TIFF checkpoint passed in Phase 3A. |
| 2 - Robust astronomy engine | Original gate passed | Verified local Gaia/ASTAP fallback, supplied sky masks, anchored overlap registration and stellar gains, offset/plane selection, held-out and injected-signal gates, and weak/disconnected diagnostics on Windows. |
| 3A - Linear TIFF | Complete | Mono/RGB input and output verified on Windows for samples, channels, WCS, and coverage. |
| 3B - Projects and jobs | Complete | Project save/reopen, panel relinking, responsive progress, and cancellation verified on native Windows Qt. |
| 3C - Preview and export | Complete | Verified shared preview/export geometry, automatic sky framing, sRGB visual previews, pan and zoom, display stretch, and GPU/CPU fallback on Windows. |
| 3D - Sky masks | Complete | Verified automatic proposals, manual tag and mask edits after reopening, and sky-only solving and fitting. |
| 3E - Foreground and composition | Complete | Verified WCS-independent foreground alignment, separate layer exports, and saved placement, seam, and crop edits on Windows. |
| 3F - Windows acceptance | Local checks passed | Packaged workflows, recovery, cancellation cleanup, and CPU fallback passed on the development host. Clean-machine validation remains open. |
| 3.1A - Panel WCS and optical metadata | Complete | Per-panel WCS status, embedded and edited optical hints, scale derivation, and older project compatibility verified on Windows. |
| 3.1B - Local plate solve settings | Complete | Gaia DR3 and ASTAP paths and database choice restored across restarts. Source and packaged Windows checks verified actionable diagnostics. |
| 3.1C - Desktop plate solve job | Complete | Packaged Windows CPU and OpenGL checks verified eligible panels, Gaia and ASTAP fallback, WCS sidecars, cancellation and retry, and project reopen and export. |
| 3.5A - Phase 2 review | Complete | Phase 2 criteria mapped and rerun on Windows, with added cases, reproduction steps, and regression thresholds recorded. |
| 3.5B - Revision | Complete | Focused tests protect the frozen narrow-overlap, saturation, and masked WCS reuse cases on Windows. |
| 3.5C - Verification | Complete | Windows source, portable CLI, and desktop results cover the frozen criteria, M42 plate solves, and the M31 20% overlap merge. |
| 3.6A - Capabilities and contract freeze | Complete | Native D05 Auto/SIP/manual-fallback evidence, bounded ASTAP-only quality query, owner TIFF/EXIF checks, and frozen fixture/numerical/budget/schema contracts recorded. |
| 3.6B - ASTAP priority and catalogs | Complete | ASTAP priority, real single and mixed D-series sets, native Automatic and explicit resolution, manual pinning, missing/incomplete catalogs, Unicode paths and ASTAP-only qualification verified on Windows. |
| 3.6C - Total solve deadlines | Local checks passed | Shared deadline, late rejection, source prep exhaustion, native worker and ASTAP cancellation/cleanup, and preserved partial results checked. |
| 3.6D - Quality and scale recovery | Local checks passed | Match/RMS limits, Gaia confidence, false-match controls, ASTAP-only FOV recovery and Gaia recovery from wrong pointing and both scale factors. The narrow blind M42 and cross-catalog quality results are recorded. |
| 3.6E - SIP and full-field diagnostics | Local checks passed | Synthetic truth, TAN/SIP selection, map and support diagnostics, both real TIFFs and independent reopened export. |
| 3.6F - Integration and acceptance | Local checks passed | Qt-free portable CLI, desktop CPU/OpenGL, settings and v1/v2 migration, cancellation/retry, preview and independent exports. Full external acceptance remains open. |
| 4A - Headless project automation | Complete | Creation, sky preflight, saved-layer export, desktop parity and scripted FITS/TIFF batch, progress, failure and cancellation checks passed on Windows. |
| 4B - Large mosaics and improved blends | Complete | Full FITS, RGB TIFF and mixed Windows runs matched the reference after conservative candidate selection. Resource, halo, cancellation and output-limit checks passed. Optional multiband evaluation is deferred. |
| 4C - Desktop command panel | Complete | Standalone CLI parity, live progress, history, cancellation, and window-close cleanup verified on Windows. |
| 5A - XISF interchange | Complete | Bounded mono and RGB attachments, WCS, units, coverage and contribution masks verified through independent reopening and copied Windows workflows. |
| 5B - ZEA sky projection | Complete | Saved projection, longitude wrap, projection domain, preview and export agreement, and copied Windows workflows passed. |
| 5C - Per-band output | Complete | Saved membership, band-local units and channels, common geometry, independent exports, and Windows desktop, CLI and batch checks passed. |
| 6 - Real-observation reliability | Local 6A–6E checks passed | The real references, native lifecycle, and source and portable product comparison are recorded. Fresh Windows acceptance remains open for the named 6E build. |
| 7 - Terrain panorama registration | 7A–7F local checks passed | Repeat the intended portable candidate on a fresh Windows 11 x64 installation. PA4 and the unsupported rotation models retain their recorded outcomes. |
| 8A - Photo export contract | Frozen for 8B | Record supported inputs, method compatibility, profile provenance, the real owner pair, and sample, WCS, cancellation and memory gates before implementation. |
| 8B - Full-resolution photo TIFF | Local checks passed | The native CPU and OpenGL desktops and Qt-free CLI produced the same real photo. Independent reopening, scientific parity, cancellation and retry passed. |
| 8B follow-up - Adaptive preview and crop | Local checks passed | Per-field locks, live update, area sampling, 1:1 inspection and interactive crop passed. The real crop matched the standalone export and the full reference region. |
| 8C - Photo color and exposure matching | Local checks passed | The matrix ramps, held-out brightness controls, real owner photo and native CPU, OpenGL and CLI products passed. Clean-machine acceptance remains open. |
| 8D - Advanced brightness and measured optics | Closed with deferred criteria | Standard gain safeguard verified locally. Advanced and optical qualification and integration deferred. [8D evidence](docs/phase-8d.md) |
| 8E and 8F - Additional models and acceptance | Deferred work | Additional optical and seam methods, bracket and HDR research and clean-machine acceptance are recorded in the [closure summary](docs/phase-8.md#phase-8-closure). |
| 9 - Desktop undo and redo | Complete | Verified project and draft history, worker revision and retention, real export parity, and the local beta 20 Windows desktop and CLI. [Stage gates](docs/phase-9.md#delivery-stages) |
| 10 - Desktop workspace and preview workflow | Complete locally | Beta 31 passed source and portable acceptance. Public distribution retains the clean-machine and redistribution checks. [10H evidence](docs/phase-10.md#10h-local-windows-results) |
| 11 - Wide-angle sky solving and mosaic merge | Superseded | Replaced by R2–R4 under [ADR-0034](docs/adr/0034-nightscape-product-reorientation.md). Test1 evidence remains a control. [Phase 11 plan](docs/phase-11.md) |
| R0 - Reorientation records | Records and baseline complete; owner review pending | ADR-0034, plan revision 4.0, the [regression manifest](docs/regression-set.md) and baseline metrics are recorded. The owner confirms targets and reviews the baseline mosaic. [R0 scope](docs/core_base_update.md#r0--reorientation-records) |
| R1–R7 - Nightscape stages | R1 in progress; R2 in source except `panaroma1` acceptance; R3 camera model started | See the [delivery stages](docs/core_base_update.md#12-delivery-stages). |

## Journal Rules

- Append an entry after each meaningful completed, partial, failed, or decision step and before handoff. Do not log every tool call.
- Keep older entries intact; append corrections. The current-state summary and phase table may be edited in place.
- Use a dated heading and three to five short bullets: change, verification, related topics/decisions, and next action.
- Distinguish implementation completion from phase acceptance. Record checks that could not run and do not imply they passed.
- Dates use ISO format. Optional timestamps use `Europe/Istanbul` with an explicit UTC offset.

## Journal

### 2026-11-15 - Preparation - Completed: development workflow established

- **Changed:** Added `AGENTS.md`, `README.md`, `questions_open_topics.md`, this journal, and ADR-0001. Established English project language, bounded development steps, scientific safeguards, and mandatory issue/progress updates.
- **Verified:** Reviewed both supplied plans and confirmed revision 3.0 explicitly supersedes the earlier infrastructure. Initial workspace inspection found only those plans and no Git repository; application tests were not applicable.
- **Related:** ADR-0001 identifies the existing Python/PySide6 baseline. Q-001 through Q-007 capture compatibility, units, fixtures, budgets, licensing, solving, and FITS validation decisions.
- **Next:** Validate the new documents, then hand off the Phase 0 package/CLI and compatibility work. No application implementation is claimed by this preparation step.

### 2026-11-15 - Preparation - Completed: documentation checks passed

- **Changed:** Finalized the five new guidance/tracking documents and the initial Phase 0 handoff; retained both supplied architecture documents unchanged.
- **Verified:** Local-link and nonempty-file checks passed across all seven Markdown files; code fences are balanced and all seven seeded topic IDs are unique. Reviewed the new text for English language and consistency with revision 3.0. No application tests were run because no implementation exists yet.
- **Related:** Q-001 through Q-007 remain open with explicit actions and closure conditions; ADR-0001 records baseline selection without claiming platform compatibility.
- **Next:** Start Phase 0 with local version control, the minimal package/headless CLI, dependency checks, and numerical contracts. The development preparation request is complete.

### 2026-11-15 - Preparation - Completed: simplified agent instructions

- **Changed:** Shortened `AGENTS.md` by about two thirds, removed repeated technical detail, and reduced Section 7 to four practical completion checks. Detailed feature and phase requirements remain in the architecture plan.
- **Verified:** Reviewed the English text and preserved the baseline, data-protection rules, and tracking duties. Local links passed; application tests were not needed for this documentation edit.
- **Related:** No new open topics or architecture decisions.
- **Next:** Use the simplified instructions for Phase 0 development.

### 2026-11-15 - Phase 0 - Started: local runtime and headless scaffold

- **Changed:** Initialized local Git and added repository ignore rules, a Python 3.13 Poetry manifest, a headless CLI, and an initial bounded FITS cutout job.
- **Verified:** Installed CPython 3.13.18 and Poetry 2.5.1 in workspace-local tooling on Windows x64. Local WSL has no Linux distribution. Dependency and application checks follow the lock installation.
- **Related:** Q-001, Q-003, Q-004, Q-007.
- **Next:** Exercise the synthetic job and numerical contracts, then run the independent desktop and offline-solver experiments.

### 2026-11-15 - Phase 0 - Partial: headless checks and first ASTAP solve

- **Changed:** Locked the scientific stack and verified read-only primary FITS access with raw scaling, validity, bounded sections, and an analytic TAN reference. Added a D05 ASTAP probe that isolates source files from solver writes.
- **Verified:** The first 12 tests and the synthetic CLI job passed on Windows x64, including a real spawned worker in an installation without Qt. ASTAP solved a public DSS cutout. Filtering legacy DSS plate keywords and cross-checking ASTAP's two output files recovered the solved WCS.
- **Related:** The initial all-wheel-only install exposed the `pims` source build. Packaging with pytest installed caused the Astropy hook to abort in optional visualization discovery. The build group allows a clean retry without the test toolchain. Q-001, Q-003, Q-006, Q-007.
- **Next:** Verify the packaged CLI, exercise the signed-texture desktop probe and CPU path, and record the remaining platform gates.

### 2026-11-15 - Phase 0 - Partial: Windows compatibility experiments passed

- **Changed:** Added the signed R32F/TAN desktop probe with a CPU raster path, documented the first numerical and resource contracts, and recorded the surface-brightness decision in [ADR-0002](docs/adr/0002-surface-brightness-reference.md).
- **Verified:** 14 tests, Ruff, mypy, and Poetry lock validation passed. The frozen CLI inspected a synthetic FITS file and ran the cutout in a spawned worker. The frozen viewport passed context recreation, 1× and 2× framebuffer checks, and automatic CPU fallback. ASTAP matched the DSS reference to 0.36 arcseconds with unchanged input and verified timeout cleanup.
- **Related:** The initial Windows desktop bundle selected a foreign ICU DLL from `PATH`. A clean-path rebuild and rerun passed. [Phase 0 evidence](docs/phase-0.md) records the build steps, the measured smoke job, licenses, and target matrix. Local link and ignore-rule checks passed. The superseded, ignored `.tooling/venv-qt-meta` environment remains on disk because the tooling policy blocked recursive cleanup.
- **Next:** Collect native Ubuntu and macOS results before closing Phase 0. The separate Phase 1 gate still requires a bounded two-panel render and independent FITS export checks.

### 2026-11-15 - Phase 0 - Completed: Windows-first development gate

- **Changed:** Revised the active plan to 3.1 and recorded the owner's Windows 11 x64 scope in [ADR-0003](docs/adr/0003-windows-first-platform-scope.md). Deferred Linux and macOS support.
- **Verified:** Reviewed the revised gate against the existing Windows job, dependency lock, ASTAP and viewport experiments, and packaged runs. Reviewed the affected documents and local links. Application tests were not repeated for this documentation change.
- **Related:** Q-001 is resolved for Phase 0 and Q-008 tracks later platform support. Reviewed Mosaic Master's local Gaia and web fallback paths alongside the general solver chain.
- **Next:** Define the two-panel Phase 1 reference fixture.

### 2026-11-15 - Scope update - Open-source TIFF workflow and camera RAW

- **Changed:** Recorded open-source distribution and components, the 12-panel 6000 × 4000 TIFF target, and camera RAW priority in revision 3.2 and [ADR-0004](docs/adr/0004-open-source-image-workflow.md).
- **Verified:** Reviewed milestone and topic consistency and checked local links. This documentation change required no application tests.
- **Related:** Q-004 tracks resource measurements, Q-005 tracks the exact license and notices, and Q-009 tracks the camera RAW input contract.
- **Next:** Define the two-panel FITS reference and use its numerical contracts for the TIFF workflow.

### 2026-11-15 - Scope update - Offline solver chain and deferred camera RAW

- **Changed:** Revised the plan to 3.3. Recorded WCS reuse, local Gaia DR3, hinted ASTAP, and blind ASTAP in order. Deferred camera RAW as an import-only option.
- **Verified:** Reviewed milestone scope and checked local links. The hinted ASTAP probe remains the existing runtime evidence. This documentation update did not implement the chain.
- **Related:** [ADR-0005](docs/adr/0005-offline-solver-chain.md), Q-006, and Q-009.
- **Next:** Continue with the Phase 1 FITS reference fixture. Implement and validate the full local chain in Phase 2.

### 2026-11-15 - Scope update - Dual first-class FITS and TIFF workflows

- **Changed:** Revised the plan to 3.4 and recorded first-class status for both FITS and linear TIFF panels in [ADR-0006](docs/adr/0006-dual-fits-and-tiff-workflow.md), amending [ADR-0004](docs/adr/0004-open-source-image-workflow.md). Updated 12-panel 6000 × 4000 benchmark targets to cover both formats.
- **Verified:** Reviewed consistency across `astro_mosaic_python_first_architecture_en.md`, `README.md`, `questions_open_topics.md`, and `AGENTS.md`. Checked local markdown links.
- **Related:** [ADR-0004](docs/adr/0004-open-source-image-workflow.md), [ADR-0006](docs/adr/0006-dual-fits-and-tiff-workflow.md), Q-004, and Q-009.
- **Next:** Define the Phase 1 deterministic two-panel FITS fixture and proceed with reference headless mosaic engine development.

### 2026-11-15 - Scope update - Mixed sky and foreground mosaics

- **Changed:** Revised the plan to 3.5. Added foreground tagging, editable masks, independent sky and foreground stitching, and composition controls for placement, seam overlap, and sky-edge crop.
- **Verified:** Reviewed scope and milestone consistency, checked local document links, and recorded the requirements in [ADR-0007](docs/adr/0007-sky-and-foreground-mosaics.md). This was a documentation update.
- **Related:** Q-010 tracks mixed-panel validation. Q-011 tracks optional generative fill for visual seam gaps.
- **Next:** Define the Phase 1 two-panel FITS reference fixture. Introduce supplied sky masks in Phase 2 and the mixed-panel desktop workflow in Phase 3.

### 2026-11-15 - Phase 1 - Started: two-panel FITS reference

- **Changed:** Defined the scaled-integer and float FITS fixtures, weighted overlap, expected pixels and mask, and analytic TAN checks. Locked CFITSIO-backed `fitsio` in the development group for independent reopening.
- **Verified:** The 14 baseline tests passed. Generated both panels and checked their dimensions, sample decoding, and selected values against the [fixture manifest](docs/phase-1.md#two-panel-fixture). The reference has 65 covered pixels.
- **Related:** Q-003, Q-004, Q-007, and ADR-0002.
- **Next:** Implement the renderer, incremental export, and CLI against the frozen reference.

### 2026-11-15 - Phase 1 - Implemented: tiled FITS mosaic and export

- **Changed:** Added the Qt-free `mosaic` command, validated WCS reuse, per-tile masked sampling and weighted blending, and atomic float32 FITS export with binary `COVERAGE`.
- **Verified:** The two-panel demonstration reopened through CFITSIO with all 65 covered pixels and the full mask matching the independent reference. Astropy also verified the FITS structure.
- **Related:** Q-003, Q-004, Q-007, and ADR-0002.
- **Next:** Run the full tests, measure a larger two-panel render and cancellation, and exercise the Windows CLI bundle.

### 2026-11-15 - Phase 1 - Verified: bounded FITS reference on Windows

- **Changed:** Defaulted the mosaic CLI to one OpenBLAS thread after measuring library import commit. Documented the bounded sampler decision, export contract, and Windows measurements.
- **Verified:** 28 tests, Ruff, mypy, and lock validation passed. CFITSIO verified all 5,111,808 pixels and coverage values with two tile reservations. The 64 MiB budget case used 89.0 MiB peak working set and 101.5 MiB peak commit. Cancellation cleaned up at the next tile boundary. The new headless Windows bundle passed the reference mosaic, inspection, and spawned smoke checks from an unrelated directory. The local DSS geometry comparison also passed.
- **Related:** [Phase 1 evidence](docs/phase-1.md), [ADR-0008](docs/adr/0008-bounded-fits-sampling.md), and Q-003, Q-004, Q-007, Q-009. Q-007 is resolved for the FITS output contract.
- **Next:** Define the TIFF metadata and sample contract before desktop acceptance. Phase 2 solver, registration, and photometric acceptance cases remain open.

### 2026-11-15 - Repository setup - Prepared initial GitHub snapshot

- **Changed:** Created the private GitHub repository and prepared the source code, tests, dependency lock, and documentation for the initial commit.
- **Verified:** Reviewed the file list against the ignore rules for local tooling, images, catalogs, caches, and build outputs.
- **Published:** Pushed `main` and verified the remote initial commit `7faa650`.
- **Next:** Continue with the linear TIFF contract.

### 2026-11-15 - Licensing - Adopted GPL version 3

- **Changed:** Added the GPL v3 text and declared `GPL-3.0-only` in the README and Python package metadata.
- **Verified:** Compared the license text with the reference project and checked the lock and built wheel metadata.
- **Related:** [ADR-0009](docs/adr/0009-gpl-v3-application-license.md) records the decision. Q-005 remains open for third-party release notices and data terms.
- **Next:** Continue the TIFF contract and review bundled materials during release preparation.

### 2026-11-15 - Phase 2 - Started: astronomy acceptance cases

- **Changed:** Set the reference thresholds for held-out alignment, relative stellar gain, faint emission, supplied sky masks, and offline solver evidence.
- **Verified:** Reviewed the cases against the Phase 2 gate and the Phase 1 FITS input and memory contracts.
- **Related:** [Phase 2 fixture criteria](docs/phase-2.md#acceptance-fixtures), Q-003, Q-006, and Q-010.
- **Next:** Connect the solver adapters and build the deterministic masked FITS fixtures.

### 2026-11-15 - Phase 2 - Implemented: masked offline solving and relative refinement

- **Changed:** Added local Gaia and ASTAP stages, WCS sidecars, supplied sky FITS masks, and opt-in stellar and background refinement.
- **Verified:** Windows M13 solves passed in hinted and blind modes with both backends. The full local fallback order, native ASTAP cancellation, and masked staging passed. Synthetic and DSS refinement checks passed, including the stellar and faint-emission gates.
- **Related:** [ADR-0010](docs/adr/0010-seiza-gaia-backend.md), [Phase 2 evidence](docs/phase-2.md), Q-003, Q-006, and Q-010.
- **Next:** Verify the updated headless Windows bundle and finish the phase handoff.

### 2026-11-15 - Phase 2 - Completed: Windows astronomy gate

- **Changed:** Recorded the solver matrix, catalog installation and update policy, and relative refinement results. Built the local headless Windows CLI with the optional Gaia binding.
- **Verified:** 37 tests, Ruff, mypy, and lock validation passed. The bundle passed native Gaia and ASTAP solves, masked sidecar reimport, refinement, independent FITS reopening, and the spawned smoke case. Measured native Gaia index memory separately from render buffers.
- **Related:** Q-006 is resolved for the offline solver and catalog deployment. [Phase 2 evidence](docs/phase-2.md) records Q-003 and Q-010 checks, with later format and desktop work still tracked.
- **Next:** Validate linear mono/RGB TIFF input and output before Phase 3 desktop acceptance.

### 2026-11-15 - Repository update - Phase 2 snapshot

- **Changed:** Recorded the Phase 2 source, tests, lock, and documentation in the GitHub snapshot.
- **Verified:** All 37 tests, Ruff, mypy, and Poetry lock checks passed before publication.
- **Next:** Validate the linear TIFF workflow.

### 2026-11-15 - Dependencies - Completed: imagecodecs added for TIFF codecs

- **Changed:** Added `imagecodecs` to `pyproject.toml` and updated `poetry.lock` to provide fast C decoders (LZW, Deflate, ZSTD) for the linear TIFF workflow.
- **Verified:** Verified `imagecodecs` 2026.11.11 import and codec availability (LZW, ZSTD). All 37 existing tests, Ruff, mypy, and `poetry check --lock` passed cleanly.
- **Related:** [ADR-0006](docs/adr/0006-dual-fits-and-tiff-workflow.md), Q-009.
- **Next:** Define and verify the linear mono/RGB TIFF input/output contract.

### 2026-11-15 - Phase 3 - Planned A–F delivery stages

- **Changed:** Updated the architecture to revision 3.6 with separate acceptance gates for TIFF, projects and jobs, preview and export, masks, composition, and Windows acceptance.
- **Verified:** Reviewed the stages against the existing Phase 3 requirements and checked the documentation links.
- **Next:** Begin Phase 3A with the linear TIFF contract and fixtures.

### 2026-11-15 - Phase 3A - Implemented the headless TIFF path

- **Changed:** Defined the [linear TIFF contract](docs/phase-3a.md) and added bounded mono/RGB source windows, shared rendering, and single-file float32 TIFF export with embedded WCS and coverage.
- **Verified:** The existing 37-test FITS regression suite, mypy, and lock validation passed after integration. A TIFF writer probe reopened interleaved float32 science samples through libtiff and located the coverage SubIFD through tifffile.
- **Related:** [ADR-0011](docs/adr/0011-linear-tiff-interchange.md), Q-003, Q-004, and Q-009.
- **Next:** Run the mono and RGB acceptance fixtures on Windows, including output reopen, resource limits, and cancellation.

### 2026-11-15 - Phase 3A - Completed: linear TIFF Windows verification

- **Changed:** Added deterministic mono and RGB TIFF fixtures, including exact two-panel blends, crop and rotation, compressed and raw windows, mixed mono input formats, bounded failure, and cancellation cleanup.
- **Verified:** All 51 tests, lint, format, mypy, and lock validation passed. libtiff reopened both TIFF science layouts. The Windows M13 RGB TIFF matched the FITS Gaia solution. With a sky mask, Gaia exhausted its match search and hinted ASTAP produced the WCS used for a successful TIFF export.
- **Related:** [Windows evidence](docs/phase-3a.md#windows-evidence), [ADR-0011](docs/adr/0011-linear-tiff-interchange.md), Q-003 through Q-005, and Q-009.
- **Next:** Start Phase 3B. Verify packaged interoperability in Phase 3F and the representative TIFF resource workload in Phase 4.

### 2026-11-15 - Phase 3B - Implemented project persistence and desktop job controls

- **Changed:** Added versioned project manifests with file fingerprints, relative paths, mosaic settings, and atomic saves. Added the PySide6 project window and a cancellable render thread.
- **Verified:** The new window launched with the Windows PySide6 installation using the offscreen platform plugin. The empty project disables rendering and cancellation.
- **Next:** Exercise reopen, relinking, responsive progress, cancellation, retry, and cleanup with generated panels.

### 2026-11-15 - Phase 3B - Completed: project and render workflow

- **Changed:** Finished the desktop entry point, project and panel settings, file relinking, and a background worker with progress and cancellation. Closing during a job now defers window teardown until cleanup.
- **Verified:** All 58 tests passed on native Windows Qt. The desktop test saved and reopened a mixed-format project, relinked a moved panel, and rendered with its saved WCS and sky mask. A GUI timer fired during the live job. Cancellation and closing removed partial output, and the cancelled render could be retried successfully.
- **Related:** [Phase 3B evidence](docs/phase-3b.md), [ADR-0012](docs/adr/0012-project-manifest-and-render-worker.md), Q-004, and Q-009.
- **Next:** Add the interactive sky preview and compare its geometry with export in Phase 3C.

### 2026-11-15 - Repository update - Published the Phase 3A and 3B snapshot

- **Changed:** Committed the linear TIFF workflow, project manifests, desktop jobs, and their documentation as `1e3a05d`.
- **Verified:** All 58 tests, Ruff lint and format checks, mypy, and Poetry lock validation passed. `git ls-remote` confirmed that `origin/main` points to `1e3a05d`.
- **Next:** Implement the Phase 3C sky preview against the cropped export grid.

### 2026-11-16 - Phase 3C - Implemented the sky preview and export workflow

- **Changed:** Shared the cropped TAN sampling path between export and the preview worker. Added a progressive viewport with pan, cursor-centered zoom, and a display-only stretch on OpenGL and CPU.
- **Verified:** Reopened the cropped FITS and RGB TIFF outputs and compared their linear samples and coverage with the matching preview samples. Both display paths agreed within one 8-bit level on the native Windows framebuffer fixture. Using typed OpenGL uniform functions corrected a float uniform dispatch error exposed by that check.
- **Related:** Q-003, Q-004, and Q-009.
- **Next:** Run the full Windows regression suite and record the desktop memory and fallback checks.

### 2026-11-16 - Phase 3C - Completed: Windows sky preview and export gate

- **Changed:** Documented the viewport and shared export geometry. Set the preview's longest edge to 512 pixels, with a 160-pixel first pass for larger grids.
- **Verified:** All 62 tests passed on Windows 11 x64 with native OpenGL enabled. Focused checks passed at 2× device scale and on the offscreen CPU path. Ruff, mypy, Poetry lock validation, and local documentation links passed. Reviewed the native desktop capture and measured both display backends on the two-panel FITS workload.
- **Related:** [Phase 3C evidence](docs/phase-3c.md), [ADR-0013](docs/adr/0013-shared-preview-grid.md), Q-003, Q-004, and Q-009. Packaged acceptance remains in Phase 3F.
- **Next:** Start Phase 3D with foreground tags, source-coordinate masks, and tests for editing, reopening, and sky processing.

### 2026-11-16 - Repository update - Prepared the Phase 3C publication

- **Changed:** Prepared the shared sky preview and export snapshot for `main`.
- **Verified:** Re-ran all 62 tests on native Windows Qt with OpenGL required. Ruff lint and format checks, mypy, and Poetry lock validation passed.
- **Next:** Confirm the remote revision, then implement Phase 3D foreground tags and sky masks.

### 2026-11-16 - Repository update - Published Phase 3C

- **Changed:** Pushed the Phase 3C sky preview and export snapshot `e60d4a9` to `origin/main`.
- **Verified:** GitHub accepted the fast-forward from `1e3a05d`. The local `main` and remote-tracking `origin/main` both resolved to `e60d4a9` after the push.
- **Next:** Continue Phase 3D with foreground checks and mask editing.

### 2026-11-16 - Phase 3D - Implemented mask proposals and editing

- **Changed:** Added local thumbnail checks, a cancellable mask job, an overlay editor, and manifest persistence for foreground overrides and source-coordinate masks. Preview, export, refinement, and project-panel solving use the effective sky mask.
- **Verified:** The initial Phase 2 M13 trial recognized the synthetic foreground in the mixed copy and found no horizon in the original. The proposal on the mixed copy did not label any injected ground pixels as sky.
- **Related:** Q-010.
- **Next:** Exercise interactive edits, bounds, cancellation, and the full solver and refinement paths on Windows.

### 2026-11-16 - Phase 3D - Completed: saved sky mask workflow

- **Changed:** Rejected short horizon candidates caused by isolated stars and narrowed the unclassified band around strong edges. Saved the edited grid and foreground override in manifest version 2, with version 1 read support.
- **Verified:** All 68 native Windows tests passed. Focused 2× and CPU desktop checks, Ruff, mypy, Poetry lock validation, and local links passed. FITS and RGB TIFF fixtures verified the mask labels. ASTAP solved the mixed M13 project panel using the proposed mask. Hinted Gaia exhausted its match search on the same masked sample.
- **Related:** [Phase 3D evidence](docs/phase-3d.md), [ADR-0014](docs/adr/0014-source-coordinate-mask-grid.md), and Q-010.
- **Next:** Start Phase 3E with an independent foreground registration fixture and preserve the sky layer geometry for composition.

### 2026-11-16 - Repository update - Published Phase 3D

- **Changed:** Committed the foreground tags and editable sky masks as `1e682b1` and pushed the snapshot to `origin/main`.
- **Verified:** All 68 native Windows tests, Ruff, mypy, Poetry lock validation, and 97 local documentation links passed. `git ls-remote` confirmed the published commit.
- **Next:** Build and test image-space foreground alignment on panels without WCS.

### 2026-11-16 - Phase 3E - Implemented independent layers and composition

- **Changed:** Added masked foreground translation, a shared horizon placement proposal, and saved composition controls. Preview and export sample the original panels and record the actual layer contributions.
- **Verified:** FITS and RGB TIFF fixtures matched known terrestrial shifts. The larger case refined its result at source resolution. The native desktop workflow on the secondary monitor proposed placement, reopened the edited composition, showed common coverage, and exported a FITS composite.
- **Related:** [Phase 3E workflow](docs/phase-3e.md), [ADR-0015](docs/adr/0015-independent-layer-rendering.md), and Q-010.
- **Next:** Run the full native regression suite and focused CPU and high-DPI checks.

### 2026-11-16 - Phase 3E - Completed: Windows layer and composition gate

- **Changed:** Documented the common-raster translation model, contribution map formats, and composition workflow. The overlap display shows common coverage independently of the feathering band.
- **Verified:** All 74 native Windows tests passed with OpenGL enabled. The focused viewport and composition workflows passed at 2× device scale, and the offscreen CPU checks passed. Ruff, mypy, Poetry lock validation, and documentation links passed. Native test dialogs opened on the secondary monitor.
- **Related:** [Phase 3E evidence](docs/phase-3e.md), [ADR-0015](docs/adr/0015-independent-layer-rendering.md), Q-004, Q-009, and Q-010. Real terrestrial captures and the 12-panel workload remain follow-up checks.
- **Next:** Begin Phase 3F with a packaged Windows build and rerun the mixed-panel workflow, recovery, cancellation, and CPU fallback checks.

### 2026-11-16 - Repository update - Published Phase 3E and test guidance

- **Changed:** Added the secondary-monitor instruction for test windows and dialogs to `AGENTS.md`. Published it with the Phase 3E source and evidence.
- **Verified:** All 74 native Windows tests, Ruff, mypy, and Poetry lock validation passed. The test runner observed dialogs on the secondary monitor. The remote points to `f236a3a`.
- **Next:** Build and verify the Windows desktop and CLI packages for Phase 3F.

### 2026-11-16 - Phase 3F - Built the Windows packages

- **Changed:** Added a repeatable PyInstaller build for the desktop and Qt-free CLI with the required TIFF codecs. Added a launcher option for visible tests on the secondary monitor.
- **Verified:** The regular desktop launcher opened a native file chooser, relinked a moved TIFF, and drew the foreground in OpenGL on the second monitor. The frozen CLI passed spawned-worker, FITS, compressed TIFF, and local solver checks.
- **Next:** Verify the remaining desktop acceptance paths in the background.

### 2026-11-16 - Phase 3F - Passed local background acceptance

- **Changed:** Added a separate frozen desktop checker that runs with the portable bundle's native libraries and supplies paths to the normal project and export entry points.
- **Verified:** Offscreen CPU and hidden OpenGL passed the mixed-layer preview and export checks, relinking, simulated save failure recovery, running-job cancellation, and retry. The offscreen source suite passed 73 tests and skipped one native viewport test. Ruff, mypy, Poetry lock validation, and documentation links passed.
- **Related:** [Phase 3F evidence](docs/phase-3f.md), Q-001, Q-004, Q-005, Q-009, and Q-010.
- **Next:** Repeat the portable check on a clean Windows 11 x64 installation. The host provided no enabled Windows Sandbox or Hyper-V instance.

### 2026-11-16 - Phase 4 planning - Added local automation and desktop terminal stages

- **Changed:** Updated the plan to revision 3.7. Scheduled the scriptable project CLI in 4A, large-mosaic checks in 4B, and the desktop terminal panel in 4C.
- **Verified:** Reviewed the plan against the current CLI, headless project loader and layer renderer, and Windows package evidence. Checked local documentation links, stage and revision references, topic IDs, and patch whitespace. This was a documentation update.
- **Related:** [Phase 4 stages](astro_mosaic_python_first_architecture_en.md#102-phase-4-delivery-stages), [ADR-0016](docs/adr/0016-local-automation.md), and Q-012.
- **Next:** Define the 4A project validation and export commands and their JSON results. Repeat the portable bundle check when a clean Windows 11 x64 installation is available.

### 2026-11-16 - Phase 3.1 planning - Scheduled astronomy engine revalidation

- **Changed:** Updated the plan to revision 3.8. Added 3.1A review, 3.1B revision, and 3.1C verification of the Phase 2 engine before Phase 4A.
- **Verified:** Reviewed the sequence and exit criteria against the original Phase 2 fixtures, solver evidence, and current Windows workflows. Checked stage and revision references, local links, and patch whitespace.
- **Related** [Astronomy engine revalidation gates](astro_mosaic_python_first_architecture_en.md#phase-35-astronomy-engine-revalidation), [Phase 2 baseline](docs/phase-2.md#acceptance-fixtures), and Q-003.
- **Next:** Start 3.1A with the Phase 2 criteria-to-evidence review and baseline rerun.

### 2026-11-16 - Phase 3.1 planning - Scheduled desktop plate solving

- **Changed:** Updated the plan to revision 3.9. Added per-panel WCS and optical metadata, local solver settings, and the desktop solve job in 3.1A–3.1C. Renumbered the Phase 2 revalidation to 3.5A–3.5C and kept its verification as the entry condition for 4A.
- **Verified:** Reviewed the plan against the FITS and TIFF metadata readers, current Gaia and ASTAP adapters, and project job and WCS sidecar contracts. Checked the phase order, cross-references, local links, and patch whitespace.
- **Related:** [Desktop plate solving](astro_mosaic_python_first_architecture_en.md#phase-31-desktop-plate-solving), [Phase 3.5 revalidation](astro_mosaic_python_first_architecture_en.md#phase-35-astronomy-engine-revalidation), Q-003, and Q-013.
- **Next:** Start 3.1A by choosing representative metadata fixtures and mapping the effective WCS states.

### 2026-11-16 - Repository update - Published Windows bundles and planning snapshot

- **Changed:** Published the Phase 3F package scripts and local acceptance evidence with architecture revision 3.9 as `6685e0f`.
- **Verified:** The staged patch passed the whitespace check, and the remote main ref resolved to `6685e0f` after the push.
- **Next:** Implement Phase 3.1A with the existing Qt-free solver and project WCS contract.

### 2026-11-16 - Phase 3.1A - Completed panel WCS and optical hints

- **Changed:** Added background WCS inspection, embedded FITS and TIFF optical hints, editable overrides in manifest version 4, and shared scale derivation for the Qt-free solver. Existing project versions reopen directly.
- **Verified:** All 79 native Windows tests passed on the secondary monitor. Rebuilt desktop packages passed CPU and OpenGL checks, including WCS refresh after relinking. The CLI passed worker and export checks. Source and packaged CLIs solved the M13 reference copy using optical hints with both Gaia and ASTAP. Ruff, mypy, lock validation, and local documentation links passed.
- **Related:** [Panel workflow and Windows evidence](docs/phase-3b.md#panel-wcs-and-plate-solve-hints) and Q-013.
- **Next:** Implement Phase 3.1B local solver settings. The pending Phase 3F clean-machine check remains tracked separately.

### 2026-11-17 - Repository update - Published Phase 3.1A

- **Changed:** Published the completed Phase 3.1A code, Windows evidence, and project records as `2534333`.
- **Verified:** The staged patch passed the whitespace check. The remote main ref resolved to `2534333` after the push.
- **Next:** Implement and verify Phase 3.1B local solver settings.

### 2026-11-17 - Phase 3.1B - Completed local solver settings

- **Changed:** Added Tools → Plate Solve Settings, per-user path storage, and a cancellable background check for Gaia DR3 and ASTAP. The dialog reports the backend prerequisites and keeps path choices available when data moves.
- **Verified:** All 84 native Windows tests passed on the session's sole active display. Separate processes checked and restored real Gaia DR3 and ASTAP D05 settings. Rebuilt CPU and OpenGL desktop checks verified diagnostics and saving. The rebuilt CLI passed worker and export checks and solved M13 with both backends. Ruff, mypy, lock validation, and local links passed.
- **Related:** [Settings workflow and evidence](docs/phase-3b.md#local-plate-solve-settings) and Q-006.
- **Next:** Implement the 3.1C background desktop solve job with per-panel progress and sidecar attachment.

### 2026-11-17 - Development guidance - Added phase drafting rule

- **Changed:** Updated [AGENTS.md](AGENTS.md#1-language-and-plan) to cover phase scope, project impact, and potential improvements during drafting.
- **Verified:** Reviewed the wording against the owner’s instruction and checked the local link and patch whitespace.
- **Next:** Apply the rule when drafting or revising phase content.

### 2026-11-17 - Repository update - Published Phase 3.1B

- **Changed:** Published the local solver settings and phase drafting guidance as `31839b2`.
- **Verified:** The staged patch passed the whitespace check and the remote main ref resolved to `31839b2`.
- **Next:** Implement Phase 3.1C on the published settings and WCS contracts.

### 2026-11-17 - Phase 3.1C - Completed desktop plate solving

- **Changed:** Added the background Plate Solve job, per-panel reports, and atomic sidecar publication. Completed solutions are attached after cancellation or failure of another panel.
- **Verified:** All 85 native Windows tests passed. The session exposed one active display. Both desktop bundles passed the real Gaia DR3 and ASTAP D05 cases, including fallback, ASTAP process and staging cleanup, retry, project reopen and export, and unchanged source hashes. The packaged CLI, Ruff, mypy, lock validation, and local links passed.
- **Related:** [Desktop workflow and evidence](docs/phase-3b.md#desktop-plate-solving) and Q-006.
- **Next:** Start Phase 3.5A with the Phase 2 evidence map and baseline rerun.

### 2026-11-17 - Repository update - Published Phase 3.1C

- **Changed:** Published the desktop plate solve job, project handoff, and packaged Windows checks as `5c4bb68`.
- **Verified:** The staged patch passed the whitespace check and the remote main ref resolved to `5c4bb68`.
- **Next:** Review and rerun the Phase 2 baseline in Phase 3.5A.

### 2026-11-17 - Phase 3.5A - Completed Phase 2 baseline review

- **Changed:** Mapped every Phase 2 criterion to the current implementation and results. Recorded fixture recipes and thresholds for narrow sky support, saturation, masked WCS reuse, and real M13 crops.
- **Verified:** The 85 Windows tests, the offline solver matrix, and both packaged desktop modes passed. The held-out synthetic P95 was 0.000558 px. CFITSIO verified masked export coverage and geometry. The exploratory embedded-to-sidecar comparison found a maximum one-ULP brightness difference within the fixture tolerance. Ruff, mypy, and lock validation passed.
- **Related:** [Phase 3.5A evidence](docs/phase-35.md), Q-003, Q-006, and Q-014.
- **Next:** Add the focused regression tests in 3.5B and use the exact M13 crop recipe during 3.5C.

### 2026-11-17 - Phase 3.5B - Completed focused regression coverage

- **Changed:** Added deterministic tests for background plane rejection in narrow overlaps, saturated-star handling, and masked WCS reuse through the CLI.
- **Verified:** All 88 native Windows tests passed. Each new test detected a deliberately bypassed check in memory. The masked FITS retained its expected science samples, coverage, WCS, and sidecar provenance. Ruff, mypy, and lock validation passed.
- **Related:** [Phase 3.5B regression results](docs/phase-35.md#phase-35b-regression-results), Q-003, and Q-014.
- **Next:** Run 3.5C with the frozen synthetic and real fixtures through the source and portable Windows CLI.

### 2026-11-17 - Phase 3.5C - Completed Windows astronomy engine verification

- **Changed:** Recorded the frozen regression rerun, new M42 offline astrometry and Documents catalog format checks, and the saved M31 project and FITS mosaic with 20% panel overlap.
- **Verified:** All 88 tests and the packaged CLI and OpenGL checks passed. CFITSIO confirmed the masked reference and exact M31 reconstruction. M42 solved with hints on the 40′ field and blind on the 55′ field. A regional conversion of the Documents XPSD catalog yielded a separate validated M42 FITS with 115 Gaia matches. The narrower blind failure is recorded in Q-015. Ruff, mypy, and lock validation passed.
- **Related:** [Phase 3.5C evidence](docs/phase-35.md#phase-35c-windows-verification), Q-003, Q-006, Q-014, and Q-015.
- **Next:** Start Phase 4A. Repeat the separate 3F clean-machine check when a clean Windows host is available.

### 2026-11-17 - Local setup - Saved Gaia paths and verified portable ASTAP

- **Changed:** Saved the verified Seiza deep Gaia DR3 catalog and matching blind index in the current Windows user's Plate Solve settings.
- **Verified:** A fresh settings dialog loaded both paths and Seiza opened both files. Five settings tests passed. The portable ASTAP CLI 2026.11.01 and D05 catalog solved the M13 reference through the packaged CLI.
- **Related:** Q-006. The ASTAP check used explicit CLI paths. The desktop ASTAP fields are currently empty.
- **Next:** Start Phase 4A from the verified 3.5C baseline.

### 2026-11-17 - Local setup - Saved ASTAP paths

- **Changed:** Saved the verified portable ASTAP executable, local catalog folder, and D05 database in the current Windows user's Plate Solve settings.
- **Verified:** A separate process opened a fresh settings dialog with both the ASTAP and Gaia paths. Both backend path checks passed.
- **Related:** Q-006.
- **Next:** Start Phase 4A from the verified 3.5C baseline.

### 2026-11-17 - Research - Compared Mosaic Master and AstroMosaic plate solving

- **Changed:** Added a [source-based comparison](docs/plate-solve-comparison.md) separating Mosaic Master's Gaia/web panel route, SetiSuite's general four-pass solver, finished-canvas Gaia solving, and AstroMosaic's offline chain. Preserved existing working-tree changes and application code.
- **Verified:** Eleven existing AstroMosaic solver/setup/desktop tests passed. Isolated actual SetiSuite methods confirmed fallback routing, approximate quad-seed acceptance, fixed-parity TAN reconstruction, and the existing stale-SIP writer regression. A mocked Seiza probe confirmed confidence rejection and retained blind scale bounds; installed 0.48.2 signatures confirmed default SIP order zero. Full SetiSuite integration and comparative real-image timing were not run.
- **Related:** Q-016 records wrong-scale recovery and distortion validation; Q-015 retains the existing M42 coverage issue. ADR-0005 and ADR-0010 remain unchanged.
- **Next:** Use the report to scope a controlled solver benchmark; Phase 4A remains the active development next step.

### 2026-11-17 - Phase 3.6 - Planned ASTAP priority and reliable solving

- **Changed:** Revised the active architecture to 3.10 and added the [detailed 3.6A–3.6F plan](docs/phase-36.md) before Phase 4A. Defined ASTAP-first solving, Automatic/manual local catalogs, 15-match evidence, proposed RMS and total-budget values, bad-scale recovery, supported SIP/edge gates, migration and downstream impacts. ADR-0017 records the priority change; application code and earlier evidence remain unchanged.
- **Verified:** Reviewed the current adapters/settings/CLI, Phase 3.5 evidence and official ASTAP sources. A hidden help-only call confirmed installed CLI-2026.11.01 options; native auto selection, match/RMS extraction and SIP solving remain 3.6A checks. Content review, all 330 local file/directory links and anchors across 34 repository Markdown files, new-file whitespace/fences, unique topic IDs and `git diff --check` passed. No application tests were needed for this planning-only change.
- **Related:** Updated Q-003/Q-004/Q-015/Q-016 and added Q-017 for ASTAP automation/quality evidence and Q-018 for deadlines/migration. Existing user working-tree changes were preserved.
- **Next:** Start 3.6A capability probes and fixture/threshold freeze; do not claim implementation or 3.6 acceptance from the plan.

### 2026-11-17 - Phase 3.6 - Clarified full-field skew and distortion diagnostics

- **Changed:** Expanded 3.6E to quantify center/interior/edge geometry with a bounded model grid and regional measured-error/support views. Separated global linear skew, nonlinear WCS displacement, local scale/shear and actual star residuals. Unsupported/model-only regions cannot be presented as measured zero distortion.
- **Verified:** Reviewed the requirement against the existing SIP, source/mask identity, shared geometry and total-budget contracts. All 330 local links/anchors across 34 Markdown files, affected code fences and `git diff --check` passed; application code and tests are unchanged.
- **Related:** Q-016 now includes the full-field diagnostic and support requirement. The current phase remains planned, with implementation starting at 3.6A.
- **Next:** Freeze grid/reference definitions, regional sample support and synthetic skew/distortion truth cases in 3.6A.

### 2026-11-17 - Phase 3.6A - Started capability probes and owner TIFF validation

- **Changed:** Added reproducible local native probes and an original bounded ASTAP D-series cone decoder. Added TIFF EXIF/XMP optical hints to panel inspection, with camera display, unit/precedence checks and preserved manual overrides. Included the owner's ignored `20.TIF`/`21.TIF` as optional local regression inputs.
- **Verified:** Baseline tests passed 87 cases with the native OpenGL case skipped. Twenty-seven focused catalog/metadata/owner/inspection tests passed, and Ruff/mypy passed before subsequent probe refinements. ASTAP CLI-2026.11.01 solved M13 with omitted/explicit Auto and produced SIP-3 with `-sip`. Independent D05 checking found 168 TAN matches at 0.629 arcsec RMS; native SIP was slightly worse at 0.683 arcsec. After EXIF scale extraction, local Gaia solved both owner TIFFs with 890/894 matches in about 5–6 seconds. Original image hashes were unchanged.
- **Related:** Q-016/Q-017/Q-018 remain active. The owner TIFFs expose wide-field support and regional validation costs, tracked under Q-019. No new backend order or complete Phase 3.6 quality policy is claimed yet.
- **Next:** Finish capability evidence, spatial validation and frozen reference thresholds, then proceed to 3.6B. Keep expensive wide-field validation inside the eventual total deadline.

### 2026-11-18 - Phase 3.6A - Completed capability/reference freeze and TIFF metadata import

- **Changed:** Recorded [3.6A evidence](docs/phase-36a.md) and the [frozen manifest](tests/fixtures/plate_solve_v36.json). Added original bounded local catalog querying, native/reproducible probes and TIFF EXIF/XMP optics/camera loading with preserved overrides. Frozen broad Gaia recovery is now 0.1–120 arcsec/pixel to include the owner wide-field images; production dispatch/quality/SIP/deadline integration is still pending.
- **Verified:** All 117 source tests passed on native Windows, including OpenGL; dialogs/windows used the second monitor. Ruff, format, mypy and lock checks passed. Actual ASTAP Auto/SIP, missing manual-catalog fallback, independent M13 associations, owner TIFF staging/metadata and broad native Gaia/SIP experiments were recorded. All original image hashes were unchanged; all three Seiza files matched bundle SHA-256/size. Final documentation checks are recorded after the handoff review.
- **Related:** Q-016–Q-019 remain implementation/acceptance topics. Independent owner SIP checking improved RMS from about 50 to 13 arcsec, but fine-grid cells without enough stars remain unvalidated. W08 is absent; no catalog was installed implicitly. Earlier user changes and evidence were preserved.
- **Next:** Start 3.6B. Keep the experimental native fits distinct from final model acceptance, and retain the full Phase 3.6F portable/desktop gates.

### 2026-11-18 - Phase 3.6B - ASTAP first and catalog selection in source

- **Changed:** Existing WCS still wins. New candidates try the configured ASTAP CLI before Gaia. Fresh settings use Automatic and explicit D-series choices remain pinned. The adapter inventories complete tile sets and records actual native database identity.
- **Verified:** Twelve focused tests passed. The pinned CLI solved M13 with native Auto/D05. A real catalog path with spaces and a character outside the Windows code page required an ASCII scratch alias, then solved with the same CLI and data. Catalog files were read through links.
- **Next:** Apply one deadline around preparation, the native backends and publication. The 15-match gate and the supported SIP decision follow in 3.6D/E.

### 2026-11-18 - Phases 3.6C–3.6E - Integrated deadline, quality gate and spatial validation

- **Changed:** Source and desktop entry points share one deadline per panel. Gaia native search and validation run in bounded Windows spawn workers. Published sidecars use the version 2 quality report and retain version 1 reading.
- **Changed:** Production acceptance checks unique local catalog associations and comparable RMS, removes rejected position/scale hints during recovery, and compares TAN and SIP with a shared spatial holdout. The new panel details view separates model displacement from measured errors.
- **Verified:** Twenty-six focused numerical, workflow and deadline tests passed. Real M13 ASTAP-only and Gaia-only runs accepted TAN. Both owner TIFFs recovered SIP-3 from incorrect 0.5× scale and pointing in the initial source run, with held-out edge P95 below 0.9 px.
- **Next:** Complete native desktop and portable checks, repeat the frozen archive comparisons, and record unsupported catalogs and any remaining numerical or deployment gates.

### 2026-11-18 - Phase 3.6F - Portable Windows and owner-image checks passed

- **Changed:** Built the updated local portable package from the locked Windows environment. Added a TIFF codec prerequisite check after the first build failed LZW verification.
- **Verified:** All 138 source tests passed. The portable CLI passed independent FITS and compressed TIFF checks. Desktop CPU and OpenGL passed the plate-solve, cancellation/retry, save/reopen and export checks. A measured live ASTAP cancellation reaped its process and cleared scratch in about 0.025 seconds.
- **Verified:** Both owner files recovered SIP-3 in the portable CLI under 45 seconds. Held-out outer P95 was 0.837 and 0.874 px. Independent D05 outer P95 was 0.895 and 0.985 px. Original hashes were unchanged and both RGB exports reopened.
- **Next:** Keep [the Windows evidence](docs/phase-36-results.md) with the package. Real dense ASTAP combinations, the narrow M42 blind limit and the separate clean-machine run remain visible.

### 2026-11-18 - Phase 3.6F - Clean native timeout reporting

- **Changed:** A supplemental blind M42 deadline test found a child result colliding with the closed parent pipe. The worker now treats that closure as expected during timeout or cancellation.
- **Verified:** Added a targeted regression. The native suite passed all 139 tests. The rebuilt CLI reported timeouts with empty stderr and withheld sidecars at both 2.5- and 6-second attempt limits. The independent compressed TIFF and FITS checks and rebuilt desktop CPU/OpenGL runs passed again.
- **Verified:** Documentation review covered 36 Markdown files, 380 local links and anchors, 19 unique topic IDs and the frozen fixture manifest.
- **Next:** Retain the verified local package and the open real-catalog/clean-machine gates.

### 2026-11-18 - Phases 3.5–3.6 - Published the local Windows baseline

- **Changed:** Pushed the existing Phase 3.5 verification, solver comparison and Phase 3.6 implementation to `origin/main` as `ebb0095`.
- **Verified:** Reran all 139 native Windows source tests with OpenGL. Ruff, format, mypy, lock and staged patch checks passed. The remote branch advertises the published commit.
- **Related:** Q-015 through Q-017 and the separate clean-machine check still track the outstanding acceptance work.
- **Next:** Started Phase 4A from the verified local baseline at the owner's direction.

### 2026-11-18 - Phase 4A - Added sky project creation and preflight

- **Changed:** Added `project create` and `project validate` with version 1 JSON results and diagnostics. Creation uses the shared project writer. Validation uses the existing sky render preparation with metadata checks and an optional output path.
- **Verified:** All 143 native Windows source tests passed, including OpenGL on the second monitor. Installed and copied Qt-free CLI checks passed. The portable checker also reopened independent FITS and compressed TIFF exports. Ruff, format, mypy and lock checks passed.
- **Related:** [Phase 4A workflow and acceptance](docs/phase-4a.md) and [ADR-0016](docs/adr/0016-local-automation.md) record the CLI contract and its use in the later automation stages.
- **Next:** Add saved-layer export with progress and cancellation, then verify mixed-project parity and scripted batches.

### 2026-11-18 - Phase 4A - Verified saved-layer CLI export

- **Changed:** Added `project export` for the saved sky, foreground and composition layers through the shared project renderer. The CLI reports bounded tile progress and handles console interrupts through the job context. FITS and TIFF check cancellation at atomic publication.
- **Verified:** All 147 native Windows source tests passed, including OpenGL on the second monitor. Installed and copied portable CLI checks passed. An active Windows console break returned exit code 130 and removed scratch files in the Python module and portable launcher. Both retried at the same destination.
- **Verified:** The portable CLI and desktop produced identical pixels, coverage and contribution masks from the saved mixed FITS/TIFF project, with matching sky WCS. The copied bundle also passed independent FITS and RGB TIFF project exports.
- **Next:** Add PowerShell and Python batch examples and run the scripted success, failure and cancellation checks for Phase 4A acceptance.

### 2026-11-18 - Phase 4A - Completed Windows batch acceptance

- **Changed:** Added Python and PowerShell 7 examples using the same JSON job list and CLI output contract. The PowerShell example handles Windows console breaks while the active CLI completes its cancellation cleanup.
- **Verified:** Both examples passed against the installed CLI and a copied Qt-free portable CLI. All four cases reproduced independent FITS and TIFF results, continued past missing inputs and occupied targets, preserved completed exports during interruption, and retried at the same destination.
- **Verified:** All 147 native Windows source tests passed, including OpenGL on the second monitor. Ruff, format, mypy, PowerShell syntax and lock checks passed.
- **Next:** Start Phase 4B resource and large-mosaic checks through the verified CLI. The separate Phase 3.6 and clean-machine checks remain open.

### 2026-11-18 - Phase 4B - Verified the full-size Windows render baseline

- **Changed:** Added the [full-size generator, runner and verifier](tools/phase4b_benchmark.py) for twelve 6000 × 4000 mono FITS, RGB TIFF and mixed sources per case. Recorded the layout, limits and acceptance checks in [Phase 4B](docs/phase-4b.md).
- **Verified:** All three full outputs passed independent sample, coverage and applicable WCS checks. Peak reservations stayed from 17.125 to 20.211 MiB. The 6 MiB halo crop matched the full RGB result, the 2 GiB output cap rejected the oversized RGB job, and console cancellation cleaned up before a full FITS retry. All 147 native Windows tests and static checks passed.
- **Verified:** The FITS crop profile recorded twelve coordinate mappings and four source reads per tile. Mapping consumed 6.888 of 10.137 seconds of the profiled render.
- **Next:** Use conservative tile candidate bounds and compare the results and timings against these fixtures before changing the blending path.

### 2026-11-18 - Phase 4B - Completed conservative tile candidate selection

- **Changed:** Added output-plane footprints for ordinary TAN and placed foreground panels, with the full path for uncertain projections. The WCS check examines serialized projection cards to catch TPV normalization. The working reservation includes the cached bounds. [ADR-0018](docs/adr/0018-conservative-panel-footprints.md)
- **Verified:** The final portable CLI produced byte-identical FITS, RGB TIFF and mixed exports with 68.0–74.0% shorter elapsed times. The matching crop used 448 mappings instead of 1,344. Tight halo, output-limit rejection, cancellation and retry passed.
- **Verified:** All 154 native Windows tests, copied CLI checks and the four installed/portable batch runs passed. Q-004 records the verified resource contract.
- **Next:** Start the Phase 4C desktop command panel with the shared CLI report and cancellation contracts.

### 2026-11-18 - Phase 4C - Connected the desktop panel to the shared CLI

- **Changed:** Added the command panel and a spawned worker using the existing CLI parser, result formats, render callbacks, and cancellation context. Recorded the working-folder and session-history behavior. [Phase 4C](docs/phase-4c.md) · [ADR-0019](docs/adr/0019-desktop-command-worker.md)
- **Verified:** All seven focused desktop and project CLI tests passed. The panel's validation and exported FITS matched standalone CLI results. A cancelled export and an export interrupted by window close removed their temporary files. The test also covered Windows pipe closure after command exit.
- **Next:** Run the full native suite and the copied Windows desktop and CLI checks.

### 2026-11-18 - Phase 4C - Completed Windows command panel acceptance

- **Changed:** Extended the copied Windows desktop checker with validation, nested worker spawning, live cancellation, and sky and composition export comparisons.
- **Verified:** All 155 native Windows tests passed with OpenGL on the second display. The windowed application and portable console produced identical validation JSON and FITS bytes. The copied desktop CPU/OpenGL checks and Qt-free portable console check passed, along with Ruff, format, mypy, and the lock check. [Windows results](docs/phase-4c.md#local-windows-results)
- **Related:** Closed Q-012. The clean-machine distribution check remains open.
- **Next:** Define the first Phase 5 extended workflow and freeze its acceptance fixture.

### 2026-11-18 - Phase 4 - Verified the publication baseline

- **Changed:** Collected the Phase 4A–4C implementation, packaging checks, examples, and evidence in one baseline commit.
- **Verified:** Reran all 155 Windows tests with native OpenGL on the second display. Ruff lint and format, mypy, and the Poetry lock check passed. Reviewed the changed paths for repository scope.
- **Next:** Publish the baseline on `main`, then define the first extended format workflow for Phase 5.

### 2026-11-18 - Phase 5A - Published Phase 4 and selected XISF

- **Changed:** Pushed Phase 4A–4C as `e0a3a39` and defined the first Phase 5 workflow and fixture criteria.
- **Verified:** Queried the remote `main` reference and confirmed that it points to the published commit. Reviewed the format contract and the shared panel and export paths.
- **Related:** [Phase 5A](docs/phase-5a.md) and [ADR-0020](docs/adr/0020-bounded-xisf-interchange.md).
- **Next:** Implement the bounded reader and atomic export and run the acceptance checks.

### 2026-11-18 - Phase 5A - Implemented bounded XISF interchange

- **Changed:** Added tiled mono and RGB XISF imports, FITS-compatible WCS and calibration metadata, and atomic sky, foreground and composition exports through the CLI and desktop.
- **Verified:** The 24 focused source tests passed, including rotated RGB comparison, both byte orders, composition contribution codes, cancellation, and exact output-byte refusal. An independent `xisf` 1.0.1 RGB fixture round trip preserved 71 covered positions, sample values, and metadata.
- **Related:** Q-020 tracks broader XISF variants.
- **Next:** Finish the native Windows suite and copied-bundle checks.

### 2026-11-18 - Phase 5A - Completed local Windows acceptance

- **Changed:** Extended the copied Windows CLI and desktop checkers with XISF project, export and preview workflows. Updated the format and workflow documentation.
- **Verified:** All 165 native Windows tests passed with OpenGL on the second display. The copied Qt-free CLI and desktop CPU/OpenGL checks passed. Independent decoding matched the RGB sky export and both composition references, including coverage and contribution codes.
- **Verified:** Ruff lint and format, mypy, the Poetry lock check, and the added documentation links passed. The clean-machine distribution check remains open.
- **Next:** Define and verify the first additional sky projection.

### 2026-11-18 - Phase 5B - Selected ZEA and froze the geometry cases

- **Changed:** Defined the first additional sky grid, its manifest compatibility, and the acceptance fixtures for wide fields, the antipode, and cropped exports.
- **Verified:** The installed WCSLIB handled oblique and polar ZEA. A nominal antipodal coordinate serialized through FITS could round-trip at the rim because of floating-point rounding, so the projection needs an explicit validity guard.
- **Related:** [Phase 5B](docs/phase-5b.md) and [ADR-0021](docs/adr/0021-zea-sky-grid.md). Q-021 tracks the limiter check.
- **Next:** Wire the projection through saved settings, the tile mapper, and both entry points.

### 2026-11-18 - Phase 5B - Implemented the shared ZEA grid

- **Changed:** Added a projection setting to the CLI and desktop and persisted ZEA in manifest version 5. Preview and export share the selected geometry. Projection changes clear the desktop composition placement.
- **Verified:** The initial geometry tests passed for the oblique grid across RA zero, equivalent FITS, TIFF and XISF exports, and coverage and reimport at the polar rim. Legacy project and TAN preview tests passed.
- **Related:** Q-021 and ADR-0021.
- **Next:** Finish the native Windows suite and copied-bundle checks.

### 2026-11-18 - Phase 5B - Completed local Windows acceptance

- **Changed:** Added copied-package checks for saved ZEA projects and desktop projection selection, preview and export. Updated the workflow documentation.
- **Verified:** All 169 native Windows tests passed on the second display. The Qt-free console and CPU and OpenGL desktop package checks passed. The independently reopened wide-field exports matched preview pixels and coverage, and the tight-budget run matched the reference.
- **Related:** Closed Q-021. The clean-machine distribution check remains open.
- **Next:** Define per-band output with an explicit filter and unit contract on the saved sky grid.

### 2026-11-18 - Phase 5C - Defined saved band selection

- **Changed:** Defined band discovery, saved panel assignments, a single-band render, and the batch job selector on the existing sky grid.
- **Verified:** Reviewed the common-filter and brightness-scale checks, mask and sidecar handling, and the shared preview and export jobs.
- **Related:** [Phase 5C](docs/phase-5c.md) and [ADR-0022](docs/adr/0022-per-band-sky-products.md).
- **Next:** Add the selection through the project reader, renderer and both entry points.

### 2026-11-18 - Phase 5C - Implemented selected-band rendering

- **Changed:** Added saved panel band assignments, discovery, band-local validation, and selection in preview, export, and both batch runners.
- **Verified:** Focused source tests exercised independent mono and RGB products on the same ZEA grid, remapped masks, rejected incompatible units and layouts, and verified cancellation, retry, and CLI reports.
- **Next:** Run the full native test suite and the copied Windows and batch acceptance cases.

### 2026-11-18 - Phase 5C - Completed local Windows acceptance

- **Changed:** Added copied-package band selection checks and verified batch jobs that export multiple bands from one saved project.
- **Verified:** All 173 native Windows tests passed on the second display. Independent FITS, TIFF and XISF comparisons matched the per-band samples, coverage, units and ZEA grid. Copied CLI and desktop CPU/OpenGL checks passed. Both batch runners passed on both launchers, including cancellation and retry.
- **Related:** [Phase 5C results](docs/phase-5c.md#local-windows-results) and ADR-0022. The clean-machine distribution check remains open.
- **Next:** Complete the outstanding distribution and real catalog acceptance checks as the required test environments become available.

### 2026-11-18 - Panel import - Filled optical metadata across all supported formats

- **Changed:** Panel settings now fills available focal length and pixel size fields during background inspection. Added native XISF instrument properties, primary-directory TIFF optics, and producer-aware FITS pitch. The CLI `inspect` command now reports optical metadata and scales. Saved panel edits override the corresponding embedded values.
- **Verified:** All 33 focused tests passed for TIFF, FITS, and XISF inspection, solver hints, numeric units, missing metadata, and panel edits. Ruff, format, mypy, and Poetry lock checks passed.
- **Related:** Q-013 and [Panel WCS and plate solve hints](docs/phase-3b.md#panel-wcs-and-plate-solve-hints).
- **Next:** Run the full native Windows suite and verify the rebuilt Windows bundles.

### 2026-11-18 - Panel import - Verified Windows optical metadata workflows

- **Changed:** Rebuilt the desktop and console launchers in `.tooling/metadata-windows/dist/windows/`.
- **Verified:** All 178 source tests passed on Windows 11 x64. The native desktop import and panel settings check filled the synthetic FITS, TIFF, and XISF fields and the fields for both owner TIFFs. Both owner files returned 24 mm and about 3.9083 µm per axis. The packaged `inspect` command agreed across the formats. The copied console and desktop CPU/OpenGL acceptance checks passed.
- **Related:** Q-013, Q-019, and [Panel WCS and plate solve hints](docs/phase-3b.md#panel-wcs-and-plate-solve-hints).
- **Next:** Run the separate clean-machine Windows check and remaining catalog acceptance cases when their test environments are available.

### 2026-11-18 - Desktop - Introduced the panel control table and application themes

- **Changed:** Added a Qt table model with four property views, editable sky inclusion, weight, band and optics, and the existing panel actions. Placed the preview below the table. Added per-user dark and light themes with dark as the default.
- **Verified:** Native Windows tests covered editing, clearing overrides, saving, relinking, solving, and theme persistence. Inspected both themes in an M13 example. Fixed stale widget colors when switching to light. Ruff, format and mypy passed.
- **Related:** [Panel control table](docs/phase-3b.md#panel-control-table) and [desktop regression](tests/integration/test_panel_table.py).
- **Next:** Verify the full Windows test suite and copied desktop workflows.

### 2026-11-18 - Desktop - Verified the panel table and theme packages

- **Changed:** Built the updated Windows launchers in `.tooling/panel-table-windows/dist/windows/`.
- **Verified:** All 179 native Windows tests passed. A second desktop process loaded the saved light theme. Copied desktop bundles passed the table, theme, preview, and export workflows with CPU and OpenGL. The copied console passed its regression suite.
- **Related:** [Panel control table](docs/phase-3b.md#panel-control-table) and [packaged desktop checks](packaging/check-windows-desktop.py).
- **Next:** Run the separate clean-machine distribution check when a fresh Windows environment is available.

### 2026-11-18 - Version control - Consolidated the verified Phase 5 and desktop changes

- **Changed:** Consolidated XISF, ZEA, per-band exports, optical metadata import, the panel control table, and desktop themes into the next commit on `main`.
- **Verified:** The remote contained one branch at the Phase 4 baseline. Ruff, mypy, and whitespace checks passed before publication. The preceding desktop verification recorded 179 passing native Windows tests.
- **Next:** Run the outstanding clean-machine and catalog checks when their environments are available.

### 2026-11-18 - Phase 3.6 - Verified real dense ASTAP catalogs on Windows

- **Changed:** Recorded D20, D50 and D80 archive identities, real Windows selection and quality results, and the measured hint requirements for the 40′ Orion field.
- **Verified:** Source and copied console runs confirmed D20/D50 successes, the D80 quality rejection, incomplete-catalog handling and blind timeout. A native desktop solve with D50 passed settings, save and independent FITS export checks with the window and dialog on the second display. All source and archive hashes matched and 42 targeted tests passed.
- **Related:** Resolved Q-015 and Q-017. Q-016 retains the cross-catalog quality findings. [Dense catalog results](docs/phase-36-results.md#dense-astap-catalog-verification)
- **Next:** Inventory Windows bundle notices. The separate clean-machine check awaits a fresh Windows environment. Windows Sandbox and Hyper-V remain disabled on the development host.

### 2026-11-19 - Release - Prepared 0.1.0 source publication and Windows candidates

- **Changed:** Added a public-facing release guide and generated component notices for the desktop and CLI. The bundles carry the application license, runtime notices, upstream supplements and a native-file inventory.
- **Verified:** Both locked Windows x64 builds completed. Checked the two ZIP layouts and their 33 desktop and 31 CLI component entries, documentation links, Poetry lock and packaging code style. Application tests were deferred at the owner's request.
- **Related:** Q-005 tracks remaining binary redistribution work. [Release guide](docs/windows-release.md) · [GitHub repository](https://github.com/Batu-98/AstroMosaic)
- **Next:** Review native corresponding sources and redistribution terms before publishing the portable binaries. The clean-machine acceptance check remains open.

### 2026-11-19 - Application tests - Prepared five merge-ready image pairs

- **Changed:** Added an [agent runbook](docs/application-tests.md) and a fixture generator for real M17 tiles, narrow skewed and wide RGB skies, and synthetic and Paranal nightscapes. The local pack includes labeled panels, masks, saved projects, hashes and a contact sheet.
- **Verified:** All pairs exceeded 10% measured support overlap. Five preflights, ten source exports, independent FITS/TIFF/XISF checks, two native CPU previews and a packaged Paranal comparison passed. Qt reported one display. All 16 focused regression tests passed, and a fresh download and rebuild reproduced the fixture hashes.
- **Related:** Q-010 tracks independently acquired foreground frames. The Paranal case uses two adapted crops of one credited panorama.
- **Next:** Use the runbook for desktop and portable acceptance on a fresh Windows installation when available.

### 2026-11-19 - Application tests - Prepared a local wide-angle capture sequence

- **Changed:** Prepared a local owner-supplied case with an accepted multi-panel sky mosaic, a quick sky pair, editable masks and a foreground diagnostic. Added an optional case entry to the local fixture index.
- **Verified:** Both ready sky projects exceeded 10% overlap on their connecting edges and passed preflight, export, independent TIFF checks and desktop CPU preview. The desktop reproduced the foreground rejection. Original input hashes matched after the run.
- **Related:** Q-010 tracks the disconnected foreground alignment and Q-016 tracks the horizon-row solve failures and quality rejections.
- **Next:** Inspect shared foreground features and refine the horizon masks before retrying the excluded frames.

### 2026-11-19 - Application tests - Verified the five source and portable CLI cases

- **Changed:** Ran SKY-01 through MIX-02 through both CLI launchers. Recorded stdout JSON, progress, elapsed time and input fingerprints under `output/application-tests/20261119-110157-116/`.
- **Verified:** Both launchers passed five preflights and ten exports. Independent FITS, TIFF and XISF reads matched across launchers. All 27 prepared files retained their SHA-256 hashes.
- **Related:** Q-003 and Q-010. Full-resolution previews confirmed 17,857 and 22,579 common pixels for MIX-01 and MIX-02 respectively.
- **Next:** Finish native renderer and visual checks and summarize the run.

### 2026-11-19 - Application tests - Completed the five native desktop cases

- **Changed:** Tested all five fixture pairs on native Windows with CPU and OpenGL previews. The local `output/application-tests/20261119-110157-116/test-report.md` links the timings, logs, screenshots and independent checks. [Recorded findings](docs/application-test-findings.md#what-the-tests-established)
- **Verified:** Both renderers passed all five cases. Desktop exports matched CLI samples and masks, and display stretch left export values unchanged. The two foreground fits recovered (+454, +8) and (+510, 0) pixels. All 13 focused regressions passed with native OpenGL enabled.
- **Related:** Q-022 tracks early automation exits. Isolated runs passed, and both renderers also opened, previewed and exported the five sky projects in one window.
- **Next:** Use a fresh Windows installation for the clean-machine check. Second-monitor placement remains unverified on the single-display host.

### 2026-11-19 - Application tests - Prepared and verified ten extended cases

- **Changed:** Added a labeled pack with three separate atlas tiles, scaled FITS, polar and skewed views, wide SIP imagery, XISF validity, per-band products, and three wide nightscapes. The [extended guide](docs/application-tests-extension.md) covers overlap, expected values, and repeat runs.
- **Verified:** All ten cases passed the source and portable CLI and native CPU and OpenGL desktop. Each entry point produced 18 exports with identical samples, coverage, contribution masks, and applicable WCS metadata. Fresh public downloads reproduced the inputs and overlap geometry. The XISF input records a new creation timestamp per build. All 26 focused existing numerical tests passed.
- **Related:** Q-003 and Q-010. The single-window desktop run also provides evidence for Q-022. The local report is `output/application-tests/extended-20261119/test-report.md`. [Extended results](docs/application-tests-extension.md#native-desktop-pass)
- **Next:** Use the extended fixtures during clean Windows distribution acceptance. Qt reported one display on this host.

### 2026-11-19 - Application tests - Repeated the local owner sequence

- **Changed:** Repeated the two ready sky projects, masked plate solves and foreground checks. Saved 60 individual test logs in the local run directory.
- **Verified:** CLI and CPU desktop TIFFs matched exactly. Native CPU and OpenGL previews passed on one display. Gaia repeated 15 accepted solutions. ASTAP D05 found one additional TAN candidate under the standard gate, and mandatory edge validation rejected it. The foreground checks reproduced the expected disconnected-overlap diagnostic. All source hashes matched.
- **Related:** Q-010 and Q-016. The local report is `output/application-tests/pa4-retest-20261119-1145/test-report.md`. [PA4 findings](docs/application-test-findings.md#local-evidence)
- **Next:** Check outer-field star support and shared terrain control points before attempting another mixed mosaic.

### 2026-11-19 - Application tests - Reviewed results and proposed follow-up work

- **Changed:** Wrote the [application test findings](docs/application-test-findings.md) with priorities and measurable checks for foreground diagnostics, masked plate solving, wide ZEA preview performance and native window lifecycle.
- **Verified:** Cross-checked the three run reports, relevant logs, current code and frozen criteria. Reviewed report and guide links.
- **Related:** Q-010, Q-016 and Q-022 track existing behavior. Q-023 records the wide ZEA warning and profiling work.
- **Next:** Collect per-pair foreground rejection details and per-region catalog measurements. Clean-machine acceptance remains open.

### 2026-11-19 - Documentation - README quick starts and project support

- **Changed:** Added a Buy Me a Coffee section, moved the source quick starts ahead of the development references, and clarified supported formats and Windows release status.
- **Verified:** README link and heading checks, the support URL (HTTP 200), the Poetry lock check, and both dependency sync dry runs passed.
- **Related:** Q-005 tracks Windows distribution.
- **Next:** Continue the Windows redistribution review and clean-machine validation.

### 2026-11-19 - Documentation - Simplified the repository README

- **Changed:** Moved setup, command examples, and technical references to the [AstroMosaic guide](docs/guide.md). Put project support and licensing directly below the README introduction and updated the Windows release guide link.
- **Verified:** All five command examples were preserved. The revised Markdown links and headings resolved, the support URL returned HTTP 200, and `poetry check --lock` passed.
- **Related:** Q-005 tracks Windows distribution.
- **Next:** Continue the Windows redistribution review and clean-machine validation.

### 2026-11-19 - Release - Recorded AstroMosaic 0.1.0 Beta 1

- **Changed:** Set the installed version to `0.1.0b1`, show it with a Beta label in the desktop title, and document the source pre-release and verification process. [Release process](docs/windows-release.md)
- **Verified:** The Windows test suite passed 178 tests with the native Qt platform. The opt-in OpenGL test passed separately. The desktop title, CLI version, Poetry lock, wheel metadata, and documentation links were checked.
- **Related:** Q-005 tracks Windows binary distribution. [GitHub pre-release](https://github.com/Batu-98/AstroMosaic/releases/tag/v0.1.0b1)
- **Next:** Complete the redistribution review and clean Windows 11 x64 acceptance before publishing portable packages.

### 2026-11-19 - Documentation - Updated the GitHub repository description

- **Changed:** Updated the GitHub About description to identify AstroMosaic as Windows astrophotography mosaic software and name its supported panel formats and offline plate solving.
- **Verified:** The full description appears in the public repository page and API response.
- **Related:** [AstroMosaic GitHub repository](https://github.com/Batu-98/AstroMosaic)
- **Next:** Review search visibility after the updated description is crawled.

### 2026-11-19 - Application tests - Verified rejection stages and prioritized follow-up

- **Changed** Reviewed the application test matrix and recorded the foreground and inverse replays in the [test findings](docs/application-test-findings.md).
- **Verified** All 37 focused layer, ZEA, solve-quality, ASTAP catalog and solve-budget tests passed. The saved six-panel PA4 group rejected all 15 pairs at the thumbnail correlation gate. A synthetic TAN-SIP inverse reproduced the all-NaN warning for invalid input and for finite directions outside the projection domain.
- **Related** Q-010, Q-016, Q-022 and Q-023. Clean-machine acceptance for the intended Windows release bundles remains open.
- **Next** Add pairwise foreground diagnostic results and verify PA4 terrain correspondences. Measure D50 catalog resource rejections separately from association and edge quality.

### 2026-11-19 - Phase 6 - Planned real-observation reliability and Windows acceptance

- **Changed** Raised the architecture to revision 3.11 and defined [6A–6E](docs/phase-6.md) for reference preparation, terrain diagnostics, masked solving, ZEA preview and native Windows verification. Specified real observational data for every test in the phase.
- **Verified** Reviewed planned datasets and gates against PA4, the real archive and wide-field references, and the Windows release procedure. Reviewed Markdown content and links for this planning change.
- **Related** Q-003, Q-005, Q-010, Q-016, Q-022 and Q-023.
- **Next** Freeze the PA4 and archive references, select the independent positive and negative mixed captures, and record the baseline before tuning.

### 2026-11-19 - Mixed panels - Traced the current processing path

- **Reviewed** Followed the desktop import, mask editing, sky solving, ground alignment, placement, and shared rendering entry points in source.
- **Verified** The import job proposes a foreground tag. Defined mask labels select the sky and ground samples. Ground alignment estimates translations, and composition placement fits a similarity transform between the two layers.
- **Related** [Mask workflow](docs/phase-3d.md#desktop-workflow), [layer workflow](docs/phase-3e.md#desktop-workflow), and Q-010.
- **Next** Use the traced foreground and sky paths when freezing real-observation references in [Phase 6A](docs/phase-6.md#6a-freeze-the-real-data-baseline).

### 2026-11-19 - Phase 7 - Researched and planned terrain panorama registration

- **Changed** Added [Phase 7A–7F](docs/phase-7.md) in revision 3.12. Planned manual terrain points first, bounded automatic matching, measured camera-model selection, and shared rendering and Windows acceptance on real captures.
- **Verified** Compared PTGui and Hugin documentation and the original panorama literature with the PA4 measurements, translation matcher, persistence and composition paths. Reviewed the phase gates and documentation links.
- **Related** Q-003, Q-005, Q-010 and [proposed ADR-0023](docs/adr/0023-terrain-control-point-registration.md).
- **Next** Prepare the Phase 6A–6B real terrain references, annotate verified overlaps, and compare the candidate models using the Phase 7A split.

### 2026-11-19 - Phases 6 and 7 - Clarified foreground responsibilities and handoff

- **Changed** Assigned the current translation baseline and PA4 diagnostics to 6A–6B. Assigned expanded control points, holdout preparation and model comparison to 7A. Documented the handoff records and the Windows build covered by each acceptance run.
- **Verified** Reviewed the updated phase scope, acceptance gates and links against the existing translation matcher, mixed export workflow and Windows release procedure.
- **Related** Q-003 and Q-010. [Handoff to Phase 7A](docs/phase-6.md#handoff-to-phase-7a)
- **Next** Freeze the real translation and rejection controls and record the 6B pair evidence before the 7A model comparison.

### 2026-11-19 - Phase 6A - Recorded the first real-observation baseline

- **Changed** Added individual case selection to the application checker. Recorded the input and catalog hashes, projects, mask versions, exports, commands and diagnostics in `output/application-tests/phase6a-20261119-155643-651/`.
- **Verified** Independently reopened four sky exports and one foreground export. The eight PA4 horizon replays matched earlier outcomes. Five real solve controls met their quality limits. All 23 PA4 source hashes matched, and all 15 foreground comparisons reproduced their correlation rejections. Rebuilding the ESO control reproduced its reference manifest byte for byte. Ruff and the new documentation links passed.
- **Related** The real ESO ALPACA pair recovered (+48, +16) source px against the landmark reference (+47.98, +16.23) px. The disjoint control returned two singleton groups. Q-003, Q-010, Q-016 and Q-023. [Phase 6A measurements](docs/phase-6.md#local-baseline-measurements)
- **Next** Complete the mixed control's sky geometry and use the saved pair results for 6B. The ALPACA sky probe produced insufficient catalog matches, so its composition remains pending.

### 2026-11-19 - Phase 6A - Verified the independent mixed reference

- **Changed** Calibrated the two real ALPACA crops against Gaia DR3 and saved source- and mask-bound sidecars and a visual composition placement.
- **Verified** Held-out P95 was 0.363 and 0.410 source px. The independently reopened sky, foreground and composition FITS files passed the coverage, sample and contribution checks. The reference files and calibration evidence are in `output/application-tests/phase6b-work/`.
- **Related** Q-003 and Q-010. [Mixed reference](docs/phase-6.md#calibrated-alpaca-mixed-reference)
- **Next** Use the mixed project for the foreground diagnostics replay and later native Windows acceptance.

### 2026-11-19 - Phase 6B - Verified foreground alignment diagnostics

- **Changed** Added pairwise support, correlation and refinement outcomes to the shared alignment operation. The desktop details dialog lists the pairs and groups and opens either selected mask.
- **Verified** All 15 PA4 scores matched the original baseline. The reduced-mask variant saved and reopened and still gave six isolated groups. The ALPACA positive, negative, support and cancellation/retry checks passed. Native CPU and OpenGL mixed previews and exports, four focused real-data regressions, Ruff and mypy passed.
- **Related** Q-003 and Q-010. [6B results](docs/phase-6.md#local-foreground-diagnostics-results)
- **Next** Instrument the PA4 horizon solves in 6C and use the recorded terrain results to prepare the 7A landmark review.

### 2026-11-19 - Phase 6C - Measured catalog limits in the real horizon row

- **Changed** Added attempt gates, effective hints and regional ASTAP read diagnostics to the source CLI and desktop details. Verified the installed CLI and complete D05 and D20 catalogs.
- **Verified** Replayed the original three D50 failures from captured native candidates. Smaller detection-bearing cones still hit 100,000 retained stars. Identified the existing bright-subset selection and validated bounded early filtering against the full D05 reference.
- **Related** Q-016 and [Phase 6C measurements](docs/phase-6.md#local-masked-solve-results). The regional records and commands are in `output/application-tests/phase6c/`.
- **Next** Verify the bounded reader across all eight PA4 horizon frames and the real solve controls.

### 2026-11-19 - Phase 6C - Verified bounded validation and protected PA4 admission

- **Changed** Adopted bright-first filtering in wide ASTAP validation. The three previously resource-limited candidates reached association at 17.69–23.92 MiB per candidate.
- **Verified** All eight horizon frames retained explicit rejection reasons. The six real solve controls passed and the D50 Orion sidecar drove an independently verified FITS export. The real desktop rejection details, mask identity, source hashes, cancellation, late publication and retry checks passed. Fifteen targeted real-data tests, Ruff, mypy and local documentation links passed.
- **Related** Q-016 and [Phase 6C measurements](docs/phase-6.md#local-masked-solve-results). The ready PA4 sky mosaic retains 15 qualified panels.
- **Next** Capture the exact real PA4 ZEA warning for 6D.

### 2026-11-19 - Phase 6D - Isolated the PA4 inverse warning

- **Changed** Screened the core projection before the shared iterative inverse. The reduced replay uses PA4-10 and the first 128 × 128 tile of the recorded ZEA grid.
- **Verified** All 16,384 directions are finite in ZEA and outside PA4-10's TAN hemisphere. The baseline hit Astropy's all-NaN reduction. The corrected real tile, mixed batches, near-rim sample and singular WCS checks passed.
- **Related** Q-023 and [6D acceptance](docs/phase-6.md#6d-reproduce-the-zea-warning-and-measure-preview-cost).
- **Next** Compare conservative ZEA panel selection with all-panel renders and finish the native timing runs.

### 2026-11-19 - Phase 6D - Verified ZEA output and adopted conservative panel selection

- **Changed** Added conservative ZEA candidate bounds for ordinary ICRS TAN and TAN-SIP sources. Documented the bound and the full traversal fallback in [ADR-0024](docs/adr/0024-conservative-zea-footprints.md).
- **Verified** The full PA4 export matched the guarded all-panel and 6A TIFF references for samples, 3,238,763 covered pixels and WCS. Profiled export time fell from 83.91 to 38.25 s. The 24 native CPU and OpenGL previews matched at both resolutions. Independent cropped, rim, FITS and XISF checks, ALPACA layer parity, PA4 hashes, 15 real-data regressions, Ruff and mypy passed.
- **Related** Resolved Q-023. [6D evidence](docs/phase-6.md#local-zea-geometry-and-performance-results) records the cold and warm timings, inverse work, TIFF reads, candidate counts and reservations.
- **Next** Investigate native close, reopen and cancellation in 6E, then check the intended portable build on a clean Windows 11 x64 environment.

### 2026-11-19 - Phase 6E - Reproduced both Windows lifecycle failures

- **Changed** Added a real-data native replay with Qt messages and window and worker lifecycle events. Release OpenGL preview resources before closing an accepted project window.
- **Verified** Replacing a window while its real export was still cancelling reproduced `0xc0000409` on CPU and OpenGL. Qt reported a running `QThread` being destroyed. The orderly close waited for cancellation and removed the temporary export. The initial orderly OpenGL run exposed a separate texture destructor running during a later worker's Python garbage collection.
- **Related** Q-022 and [6E requirements](docs/phase-6.md#6e-verify-native-lifecycle-and-windows-packages). Initial traces are in `output/application-tests/phase6e/`.
- **Next** Rerun the native transitions with the OpenGL cleanup and verify packages built from the updated source.

### 2026-11-19 - Phase 6E - Verified the local Windows candidate

- **Changed** Built and inventoried the desktop and CLI packages from the same source snapshot. Recorded their ZIP and executable hashes and resolved Q-022.
- **Verified** Eight normal native lifecycle sequences passed with clean cancellation and same-name retry. The nine real products matched on all six source and portable entry points. The regular packaged launcher exported the M17 TIFF and exited normally. CLI solve admission, desktop M13 and PA4-07 checks, the frozen input hashes, 20 real-observation tests, Ruff and mypy passed.
- **Related** [6E evidence](docs/phase-6.md#local-windows-lifecycle-and-package-results), Q-022 and Q-005. Candidate files are in `.tooling/phase6e-20261119/artifacts/`.
- **Next** Record fresh Windows 11 x64 acceptance for the exact candidate and finish the redistribution review. The development host has Windows Sandbox and Hyper-V disabled.

### 2026-11-19 - Phase 6 - Prepared the source checkpoint

- **Changed** Collected the Phase 6 implementation, real-observation tests and updated architecture and test guides for `main`.
- **Verified** Matched all changed Python files to the verified 6E snapshot. Ruff, mypy and the repository link checks passed.
- **Related** [6E evidence](docs/phase-6.md#local-windows-lifecycle-and-package-results) and Q-005.
- **Next** Run fresh Windows acceptance for the recorded 6E archives.

### 2026-11-19 - Documentation - Recorded version control and release rules

- **Changed** Added the Git workflow, application and schema version rules, beta tags, and release verification to [AGENTS.md](AGENTS.md#10-version-control-and-releases).
- **Verified** Reviewed the rules against the current package version and release procedure. Checked all links in `AGENTS.md` and ran `git diff --check` for the documentation edits.
- **Related** [Release procedure](docs/windows-release.md#record-a-release) and Q-005.
- **Next** Apply the rules when preparing the next release.

### 2026-11-19 - Phase 6 - Advanced the development beta

- **Changed** Set the application version to `0.1.0b2` and recorded the version of the earlier Phase 6E build.
- **Verified** `poetry check --lock`, the wheel metadata, CLI version, and desktop title passed. The real M17 project validated and reopened after saving with the new application version.
- **Related** [Version control and releases](AGENTS.md#10-version-control-and-releases) and [Phase 6E evidence](docs/phase-6.md#local-windows-lifecycle-and-package-results).
- **Next** Build matching `0.1.0b2` Windows packages and complete the fresh-installation checks for that build.

### 2026-11-20 - Phase 7A - Measured the first PA4 terrain overlap

- **Changed** Reviewed 15 PA4 pair outcomes against both saved mask variants. Measured corresponding branches on 04–05 and compared translation and similarity on the same held-out landmarks. Extended the ALPACA translation reference and inventoried three real PASSTA panning captures.
- **Verified** Six PA4 source hashes and both sets of mask labels matched the Phase 6 inventory. PA4 held-out forward P95 fell from 306.08 to 72.11 px on visible terrain. Only two of ten quality-checked landmarks had joint ground support in the original masks. ALPACA translation reached 1.43 px held-out P95. Four foreground regressions passed, both local reports replayed byte-for-byte, and the PASSTA archive passed ZIP integrity and three image opens.
- **Related** Q-003 and Q-010. The [7A measurements](docs/phase-7.md#initial-7a-measurements) describe the open pair diagnoses and replay procedure.
- **Next** Independently re-mark the plausible overlaps and review the ground masks. Resolve the PASSTA calibration orientation and qualify the independent nightscape and depth-change cases.

### 2026-11-20 - Phase 7A - Froze the real reference set

- **Changed** Measured PA4-02/03 and 05/06 and reverse-refined the 04/05 points. Added Oxford Boat, La Silla, PASSTA and Adirondack controls with recorded source identity and fit/held-out assignments.
- **Verified** Boat similarity reached 1.02/1.16 px forward/reverse held-out P95 and La Silla translation reached 0.94 px in both directions. PASSTA's clockwise sensor orientation won on all three edges and the pairwise rotation loop closed to 0.0041°. Adirondack had about 122 px difference between near and far shifts. The six follow-up reports replayed byte-for-byte and four foreground tests passed.
- **Related** Q-003 and Q-010. [Frozen 7A references](docs/phase-7.md#frozen-7a-references)
- **Next** Implement and verify 7B with the fixed ALPACA and Oxford point cases. Keep PA4 ground-mask and depth hypotheses for terrain review and further model validation.

### 2026-11-20 - Phase 7B - Verified the headless manual terrain fit

- **Changed** Added the Qt-free manual control-point fit and `project fit-foreground`. It reports validation, anchored translation or similarity, per-point errors and rejected links. Project geometry persistence remains scheduled for 7E.
- **Verified** ALPACA, the two- and three-view Oxford cases, and La Silla passed the held-out limit. Adirondack, an inconsistent real-data cycle and underconstrained inputs returned rejection diagnostics. Cancellation and retry preserved the previous saved alignment. The full suite passed 199 tests with two opt-in OpenGL skips. The final focused replay passed 26 tests with the same skips. Five CLI control replays, Ruff and mypy passed.
- **Related** Q-003, Q-010 and ADR-0023. [7B command and results](docs/phase-7.md#run-a-manual-terrain-fit)
- **Next** Start the 7C bounded feature matching comparison with the 7B point sets and preserve the public negative controls.

### 2026-11-21 - Phase 7C - Evaluated bounded automatic terrain matching

- **Changed** Added optional SIFT point proposals and independent audits to the read-only foreground CLI. Added full-support thumbnails, mutual feature checks, source-patch refinement and spatial inlier requirements to the shared anchored fit.
- **Verified** The audited three-view Oxford graph reached 0.97 px maximum edge P95 and La Silla reached 0.98 px. The disconnected ALPACA group and Adirondack produced zero false links. Manual points recovered sparse ALPACA mask support at 1.43 px. The automatic ALPACA translation missed its frozen tolerance. Both PA4 mask variants and PASSTA remained disconnected. The full suite passed 204 tests with two opt-in OpenGL skips. Seven manual and missing-backend checks passed separately without OpenCV on the Python path. Ruff, mypy and the documentation link checks passed.
- **Related** Q-003, Q-005, Q-010 and [7C results](docs/phase-7.md#7c-real-observation-results). Ten Qt-free CLI reports repeated byte-for-byte with matching project hashes. Oxford and PA4 reservations peaked at 63.4 and 112.1 MiB respectively.
- **Next** Carry the frozen PASSTA calibration and landmarks into 7D. Review the local wheel inventory before any portable adoption.

### 2026-11-21 - Phase 7D - Evaluated rotation and retained translation and similarity

- **Changed** Added an offline replay for anchored rotation, one shared focal adjustment, one shared radial adjustment and the planar baselines. The replay uses the frozen observations and verifies calibration, crops, pixel scale, inverse maps and boundary samples.
- **Verified** PASSTA's independent loop closed to 0.0041°. The worst held-out P95 was 6.90 px with fixed calibration and 4.13 px with the best radial candidate. Adirondack rejected both a global pose and the far subset. The PA4 metadata estimate reached 8.34 and 3.07 px on visible terrain and kept the masked links unsupported. The report replayed byte-for-byte and the NumPy geometry agreed with the separate OpenCV probe. The full suite passed 205 tests with two opt-in OpenGL skips. Seven focused tests passed without OpenCV on the Python path. Ruff, mypy and the documentation link checks passed.
- **Related** ADR-0023, Q-003, Q-010 and [7D measurements](docs/phase-7.md#7d-real-observation-results).
- **Next** Integrate the verified translation and similarity models in 7E and check legacy saved translations, tile sampling, and scientific sky independence.

### 2026-11-21 - Desktop Plate Solve - Start directly in untitled projects

- **Changed** Removed the sidecar folder prompt from Plate Solve and Revalidate Plate Solution. Untitled projects use the local application data directory. Saved projects use their sibling WCS directory.
- **Verified** Five native Windows desktop tests passed. An untitled real M13 panel solved from the Plate Solve button with ASTAP D05 and zero folder requests. The saved project reopened with the generated sidecar and its input hash was preserved. The new 0.1.0b2 desktop executable started and closed cleanly.
- **Related** [Desktop plate solving](docs/phase-3b.md#desktop-plate-solving).
- **Next** Verify the packaged Phase 7 CLI and inventory the local development bundles.

### 2026-11-21 - Windows - Built local 0.1.0b2 with the Phase 7 CLI

- **Changed** Built the desktop and CLI from a hashed working-tree snapshot and the Poetry lock. Built a separate optional SIFT CLI with the measured OpenCV wheel. Archived the complete bundles with their notices and SHA-256 hashes.
- **Verified** The desktop reported 0.1.0b2, contained the corrected Plate Solve handler, and exited cleanly. Both CLIs reported 0.1.0b2. The standard CLI fit Oxford's three-view manual control at 1.10 px P95. The SIFT CLI reached 0.97 px on Oxford and 0.98 px on La Silla and rejected the disconnected ALPACA, Adirondack and PA4 controls. The suite passed 205 tests with two opt-in OpenGL skips. Ruff, mypy and documentation link checks passed.
- **Related** [Local release verification](docs/windows-release.md#verification-status), Q-005 and [Phase 7 commands](docs/phase-7.md#run-the-automatic-terrain-fit). Local replay reports are stored in `output/application-tests/plate-solve-phase7-20261121/`.
- **Next** Integrate Phase 7 geometry into rendering and project persistence. Use the local bundles for development, and verify an exact tagged build on a fresh Windows host before public distribution.

### 2026-11-21 - Phase 7 - Reviewed readiness for 7E

- Reviewed the working tree against the 7A–7F gates. The headless fit reports candidate poses. The foreground tile sampler and its footprint calculation still use saved panel shifts.
- Reran the 12 focused real-observation regressions for control points, automatic matching and the camera-model comparison. All 12 passed with the isolated OpenCV provider. In the standard environment, eight passed and the four provider-dependent checks skipped.
- Start 7E by saving and reopening Oxford's three-panel similarity fit and checking rendered samples and coverage. Keep ALPACA as the saved-translation control and verify sky-only samples, coverage and WCS for a mixed scene. [7E criteria](docs/phase-7.md#7e-integrate-geometry-rendering-and-persistence)

### 2026-11-21 - Desktop command panel - Opened at startup and recorded operation summaries

- **Changed** Opened the Command Panel at startup at its minimum dock height. Added project, panel and settings summaries and desktop job outcomes to the bounded session log, including while hidden.
- **Verified** All 207 tests passed on native Windows with OpenGL and the optional SIFT provider. Six focused desktop tests passed on native Windows and with Qt offscreen. Ruff, mypy, the Poetry lock check and the documentation link review passed.
- **Related** Q-012 and the [command panel workflow](docs/phase-4c.md#desktop-workflow).
- **Next** Include the updated command panel checks in the next Windows package verification.

### 2026-11-21 - Desktop sky preview - Recovered the two-panel TIFF project

- **Changed** Added desktop and Command Panel guidance for missing sky metadata and empty sky previews. Prepared a separate project with relative linear sRGB copies, the verified WCS and a TAN grid that encloses both panels.
- **Verified** The original project reproduced the missing filter and brightness diagnostics. The old grid covered one panel. The reopened preview covered 120,324 samples, including 25,786 shared by both panels. Native Windows CPU and OpenGL previewed it on the second display. Both CLIs validated the project, all 28 focused tests passed, and Ruff and mypy passed. The original project, images and sidecar hashes matched.
- **Related** Q-024 and [sky preview setup](docs/phase-3c.md#desktop-workflow).
- **Next** Carry the diagnostic checks into the next desktop package verification.

### 2026-11-21 - Source integration - Verified terrain and desktop changes for main

- **Changed** Prepared the Phase 7 terrain work, desktop solving, command panel, sky preview diagnostics and their records as separate source commits for `main`.
- **Verified** All 207 tests passed on native Windows with OpenGL and the isolated SIFT provider. The desktop checks used the second display. The standard environment passed seven terrain checks with four optional provider checks skipped. Ruff, mypy, the Poetry lock check and local documentation link checks passed.
- **Related** Q-003, Q-010, Q-012 and Q-024.
- **Next** Use the verified translation and similarity controls for Phase 7E. Include the desktop diagnostic checks in the next Windows package verification.

### 2026-11-21 - Windows build - Assigned beta 3 to the merged desktop fixes

- **Changed** Set the development version to `0.1.0b3` for a new local Windows build from the merged source.
- **Verified** The older `0.1.0b2` executable matches its archived launcher. Its source snapshot precedes the Command Panel startup and sky preview diagnostic changes.
- **Related** Q-012, Q-024 and the [Windows build workflow](docs/windows-release.md#build-portable-windows-packages).
- **Next** Build from this source revision and verify the title, Command Panel and Build Preview in the resulting Windows package.

### 2026-11-21 - Windows build - Verified the beta 3 desktop package

- **Changed** Built the desktop and standard CLI from clean commit `900dba19dc7de1c326c8c17878e812d64085a963` using the Poetry lock. Placed the desktop runtime and provenance in a versioned local folder.
- **Verified** The production EXE title and bundled CLI both reported `0.1.0b3`. On the second display, CPU and OpenGL reopened the copied package runtime, verified the default Command Panel and hidden history, reproduced both missing metadata diagnostics and built the recovered two-panel preview with 120,324 covered samples. The test used the same embedded desktop and preview modules as the launcher. The original project, images and sidecar hashes matched.
- **Related** Q-024, Q-025 and [Windows build verification](docs/windows-release.md#verification-status).
- **Next** Use this local beta for the combined desktop fixes. Record fresh Windows acceptance for a future tagged package.

### 2026-11-21 - Development workflow - Recorded Windows build handoff rules

- **Changed** Added instructions to `AGENTS.md` for delivering versioned Windows builds, recording their source commit and verifying the changed workflow in the packaged runtime.
- **Verified** Reviewed the rules against the release procedure and beta 3 evidence. Checked the document links and diff.
- **Related** Q-025 and [Local Windows Build Handoff](AGENTS.md#local-windows-build-handoff).
- **Next** Apply the handoff checks to the next Windows executable delivery.

### 2026-11-21 - Sky preview - Defaulted unlabeled panels to Unspecified

- **Changed** Shared the `Unspecified` fallback between desktop band selection, CLI project discovery and sky rendering. Assigned version `0.1.0b4` for the Windows handoff.
- **Verified** Fifteen focused tests passed. The saved two-panel project lists both panels in `Unspecified` and reaches brightness validation. Explicit labels still form their own groups. Ruff, mypy and the Poetry lock check passed.
- **Related** Q-024 and [sky band selection](docs/phase-5c.md).
- **Next** Verify the automatic label and a successful two-panel preview in the beta 4 desktop package.

### 2026-11-21 - Windows build - Verified the default sky band in beta 4

- **Changed** Built beta 4 from clean source commit `6ca71f54f89c7474ffe8376ddb18fa70f65d7aa5` with the Poetry lock. Saved the desktop runtime and build record in a versioned local folder.
- **Verified** All 208 tests passed on native Windows with OpenGL and the isolated SIFT provider. The packaged CLI listed both original panels in `Unspecified`. The production EXE reported beta 4. Native CPU and OpenGL on the second display previewed the unlabeled real linear TIFF copies with 120,324 covered samples. Source TIFF and project hashes matched, and the original display TIFFs reached brightness validation.
- **Related** Q-024, Q-025 and [Windows build verification](docs/windows-release.md#verification-status).
- **Next** Use beta 4 for the automatic band workflow and retain the real TIFF check for subsequent Windows packaging.

### 2026-11-21 - Plate Solve - Show activity while solving a panel

- **Changed** Enabled a busy progress bar during eligibility checks and solving. The status names the active panel in the batch and advances at every panel boundary. Assigned version `0.1.0b5` for the Windows handoff.
- **Verified** The new assertion reproduced the earlier bar staying at 0%. After the fix, 19 targeted tests passed, including cancellation with partial outcomes and a retry. Ruff, mypy and the Poetry lock check passed.
- **Related** Q-026 and [desktop plate solving](docs/phase-3b.md#desktop-plate-solving).
- **Next** Verify the animation during a real solve in the portable Windows runtime.

### 2026-11-21 - Windows build - Verified plate solve progress in beta 5

- **Changed** Built the beta from clean source commit `1c787b56176ccd9bf58befe1bb397f189301a825` with the Poetry lock. Saved the desktop and its build record in the versioned local folder.
- **Verified** All 208 source tests passed across offscreen and native OpenGL runs. The desktop title and bundled CLI reported `0.1.0b5`. On the second display, the packaged runtime animated through a single M13 DSS solve, a batch, cancellation and retry, and revalidation with either preview backend active. ASTAP D05 solved the real panels. Cancellation retained the completed WCS. The observational fixture and its staged copies kept their hashes.
- **Related** Q-026 and [Windows build verification](docs/windows-release.md#verification-status).
- **Next** Retain the active-panel and cancellation checks for subsequent desktop builds.

### 2026-11-21 - Phase 4 follow-up - Add dialog-free project operations

- **Changed** Audited file dialogs and the saved-project CLI boundary. Added Command Panel `session` commands for the live project and headless preparation for moved sources, plate solving, labeled masks, foreground alignment and composition placement. Assigned version `0.1.0b6` for the Windows handoff.
- **Verified** Source regressions exercised first save, occupied filenames, unsaved changes, export from the active project, relink and close without a dialog. CLI regressions covered reopen, WCS reuse, successful publication, failure and cancellation cleanup, label import and composition export.
- **Related** Q-027, [headless preparation](docs/phase-4a.md#prepare-a-project-without-the-desktop) and [live desktop commands](docs/phase-4c.md#control-the-active-project-without-dialogs).
- **Next** Run the complete source suite and verify the new CLI and session workflows in portable Windows builds.

### 2026-11-21 - Windows build - Verified beta 6 project automation

- **Changed** Built both launchers from clean source commit `a4ad3825adbf816c8a70246ecb24740998938d63` with the Poetry lock. Saved each runtime with its version and launcher checksum.
- **Verified** All 215 source tests passed across offscreen and native OpenGL. Ruff, mypy and the Poetry lock check passed. The second-display desktop run used real M13 data for first save, overwrite refusal, solve, preview, export from unsaved state, relink and close with zero dialogs. The Qt-free CLI recovered from a solve deadline and reopened an M13 FITS with 16,384 covered samples. It imported the two real Paranal editor-grid masks, aligned the foreground, checked both placement paths and reopened the composition TIFF with 1,434,510 covered samples. The original files and manifests kept their hashes.
- **Related** Q-027 and [Windows build verification](docs/windows-release.md#verification-status).
- **Next** Retain the dialog and atomic publication regressions. Continue the planned terrain pose persistence and rendering in [Phase 7E](docs/phase-7.md#7e-integrate-geometry-rendering-and-persistence).

### 2026-11-21 - Sky preview - Recovered a saved sRGB project

- **Changed** Prepared a separate visual preview project for the most recently saved copy of the two-panel TIFF project. It references the existing float32 linear-light conversions and uses a sky grid that covers both fields.
- **Verified** Reproduced the brightness-unit failure with the beta 6 CLI. Both original TIFFs have sRGB profiles and no `BUNIT`. The current WCS sidecars and the linear copies agree on a 33 × 33 sample grid per panel. The beta 6 CLI accepted the new project, and the native second-display OpenGL preview covered 120,324 samples, including 25,786 shared by the two panels. The inputs, current manifest and attached WCS files kept their hashes.
- **Related** Q-024 and [desktop sky preview](docs/phase-3c.md#desktop-workflow).
- **Next** Use the prepared project for the relative visual preview.

### 2026-11-21 - Documentation - Map the current application workflows

- **Changed** Added a [workflow reference](docs/workflows.md) for desktop, CLI and batch use, including the panel, solver, layer, preview, export and recovery branches. Linked it from the guide.
- **Verified** Parsed nine Mermaid flowcharts, checked 64 relative file and section links, and compared the documented commands and desktop controls with the beta 6 source.
- **Related** Q-024, Q-026 and Q-027.
- **Next** Update the reference when the implemented workflows change.

### 2026-11-21 - Sky preview - Implemented automatic framing and sRGB preview

- **Changed** Added WCS framing, a visual sRGB sky preview and explicit export grid adoption to the desktop and session commands.
- **Verified** The initial focused source suite passed 21 tests. The original TIFFs with their existing solved WCS covered 109,331 preview samples, including 23,020 shared samples. Science preflight rejected the encoded inputs even with a common-scale declaration.
- **Related** Q-028 and [ADR-0025](docs/adr/0025-automatic-sky-preview.md).
- **Next** Run the fresh solve workflow and verify the locked beta 7 Windows package.

### 2026-11-21 - Sky preview - Rechecked the PA4 ZEA case

- **Changed** The PA4 crop regression exercises the visual preview with the original sRGB TIFFs and checks that scientific export rejects them.
- **Verified** All four real PA4 ZEA tests passed. The 384 × 384 preview retains 4,869 covered samples. Pruned and all-panel sampling agree byte for byte, with identical coverage and WCS.
- **Related** Q-028 and [Phase 6D results](docs/phase-6.md#local-zea-geometry-and-performance-results).
- **Next** Finish the complete source and packaged preview checks.

### 2026-11-21 - Windows build - Verified beta 7 sky previews

- **Changed** Built the desktop and CLI from clean source commit `023595ec62f4d634da64ebb7f37e0f0744a0021d` using the locked dependencies. Recorded both launcher hashes and the build time in their versioned directories.
- **Verified** Source OpenGL and packaged CPU and OpenGL each solved the original TIFFs and previewed both panels in an untitled project. The packaged runs matched 109,331 valid samples and 23,020 shared samples on the second display. Both launchers report beta 7. Source checks passed 217 offscreen tests and two native OpenGL tests. Ruff, mypy and the Poetry lock check passed.
- **Related** Resolved Q-028. [Windows build record](docs/windows-release.md#verification-status) · [Preview workflow](docs/phase-3c.md#desktop-workflow).
- **Next** Retain the preview and export boundary regressions. The planned terrain work continues in Phase 7E, with clean-machine and public distribution checks tracked separately.

### 2026-11-21 - Phase 8 - Proposed configurable color photometry and optics

- **Changed** Added a method catalog and staged acceptance for photo export, profile conversion, exposure and brightness matching, lens geometry and vignetting. Linked the proposal from the active architecture.
- **Verified** Reviewed the proposed methods against the current beta 7 processing contract, published PTGui behavior, Mosaic Master source and the ICC and lens references. Checked the outline and document links.
- **Related** Q-029 and [proposed ADR-0026](docs/adr/0026-configurable-color-photometry-and-optics.md).
- **Next** Freeze the 8A contracts and reference data when the owner schedules Phase 8. Use the two original sRGB TIFFs for the 8B photo export acceptance.

### 2026-11-21 - Phase 7E - Integrated saved terrain poses and tile rendering

- **Changed** Added an output option to the terrain-fit command and integrated accepted translations and similarities with the shared foreground renderer, horizon placement and version 7 manifests. Assigned version `0.1.0b8` for the Windows handoff.
- **Verified** The nine real control-point checks passed. The independent Oxford Boat bilinear comparison, unpruned render, legacy ALPACA coverage, invalidation and cancellation, and Paranal sky parity and composition passed. The focused project and layer checks and scoped mypy checks passed.
- **Related** Q-003, Q-010 and [7E source results](docs/phase-7.md#7e-source-results).
- **Next** Build the locked beta and repeat the saved alignment workflow with the Windows launchers.

### 2026-11-21 - Windows build - Verified beta 8 terrain geometry

- **Changed** Built both launchers from clean commit `3ab8e3eb8f899da31722316ec06002d0e74a4c0f` using the Poetry lock. Recorded the build time and launcher hashes in the versioned directories.
- **Verified** The console saved and exported Oxford and ALPACA, rejected the Adirondack fit, and reopened the Paranal composition with sky bytes preserved. The bundled desktop on the secondary display matched the Oxford console export with both CPU and OpenGL. Source passed 220 offscreen and two native tests. The isolated SIFT save, Ruff, scoped mypy and Poetry lock checks passed. Full-tree mypy still reports an existing missing return annotation in the real ZEA regression.
- **Related** Q-003, Q-005, Q-010 and [beta 8 package results](docs/phase-7.md#7e-local-windows-package-results).
- **Next** Add the 7F desktop point-review workflow and run the remaining clean-machine checks on its candidate.

### 2026-11-21 - Phase 7F - Implemented desktop terrain point review

- **Changed** Added masked panel comparisons, original-pixel detail, point editing and fit diagnostics to the Align Foreground submenu. Accepted fits are applied separately from the draft. Manifest version 8 preserves disabled points. Assigned version `0.1.0b9` for the local Windows handoff.
- **Verified** Nine native tests passed with the second display and OpenGL, including the six editor regressions. Oxford passed manual edits and retry. ALPACA and La Silla passed the fit gates. Adirondack and PA4 remained disconnected. Paranal composition and sky parity passed. Ruff, scoped mypy and the lock check passed.
- **Related** Q-003, Q-010 and [desktop point review](docs/phase-7.md#review-and-edit-control-points-in-the-desktop).
- **Next** Build the locked beta and repeat the desktop lifecycle, exports and frozen CLI controls in the copied Windows runtimes.

### 2026-11-21 - Windows build - Verified beta 9 terrain review locally

- **Changed** Built both launchers from clean commit `ba8d217ed22688f6f4c48296cc040a6bc18d5eda` using the Poetry lock. Recorded build time, launcher hashes and real-data results in the versioned directories.
- **Verified** The copied native CPU and OpenGL runtimes on the second display passed point review, save and reopen, cancellation, close during render and retry. Oxford produced 588,078 covered foreground samples at 1.23 px held-out P95. Paranal sky and composition matched the console, ALPACA legacy export retained 80,158 samples, and the La Silla, Adirondack and six-panel PA4 outcomes matched the source checks. The full offscreen and opt-in native suites passed.
- **Related** Q-003, Q-005, Q-010 and [7F local results](docs/phase-7.md#7f-local-windows-results).
- **Next** Run the shared 6E and 7F matrix on a fresh Windows installation. No separate Windows test environment was available on the development host.

### 2026-11-21 - Documentation - Completed: expanded README with structured project details

- **Changed:** Expanded `README.md` while preserving existing header, support, license, and quick-start links. Added structured sections covering processing highlights, pipeline design, codebase layout, astronomical data/solvers, dependency specs, developer setup, and binary packaging using alternative terminology and an organized sequence.
- **Verified:** Validated markdown formatting and confirmed all relative documentation, decision record, license, and phase links resolve to existing paths. Application tests were not required for this documentation-only edit.
- **Related:** None.
- **Next:** Proceed with the scheduled Phase 8 scoping or clean-machine acceptance validation when requested.

### 2026-11-21 - Plate Solve - Show stage progress and a larger job bar

- **Changed** Added progress at WCS eligibility, solver preparation, search, validation and sidecar publication. The desktop shows a wide bar, numeric percentage, active panel and backend, and elapsed time. Assigned version `0.1.0b10` for the local Windows handoff.
- **Verified** The 29 targeted source checks passed, including monotonic displayed progress, cancellation and retry, offline solve policy and budgets, rendering and the headless project workflow. Ruff, scoped mypy and the Poetry lock check passed.
- **Related** Q-026 and [desktop plate solving](docs/phase-3b.md#desktop-plate-solving).
- **Next** Verify real solves, the wider layout, and cancellation in the locked beta 10 Windows runtime.

### 2026-11-21 - Windows build - Verified beta 10 Plate Solve progress

- **Changed** Hid the Command Panel's idle progress indicator. Built both beta 10 launchers from clean source commit `ca0238003f8631ff1eb93ceb0e5def27c4ee2be4` using the Poetry lock.
- **Verified** Real M13 solves showed intermediate percentages and stable elapsed updates on the second display in the copied CPU and OpenGL runtimes. Both themes and the compact layout passed. Batch cancellation at 68% retained the first solution and retry completed the remaining panel. Standalone ASTAP solving and input preservation passed. Source passed 227 offscreen tests and the two opt-in native checks.
- **Related** Q-026 and [beta 10 progress results](docs/phase-3b.md#beta-10-progress-verification).
- **Next** Retain the real single, batch and cancellation checks for future Windows packaging.

### 2026-11-21 - Phase 8A - Froze the first photo export contract

- **Changed** Scheduled Phase 8 and fixed the accepted photo inputs, tone modes, TIFF layout, geometry, and science parity controls for 8B.
- **Verified** Both original TIFF hashes and their shared ICC fingerprint matched. Their saved Gaia solutions reproduced the 8917 × 10259 grid and 109,331 covered preview samples. Little CMS read the exact ICC registry profile and reported the expected colorants.
- **Related** Q-029 and [8A acceptance limits](docs/phase-8.md#8a-frozen-photo-export-contract).
- **Next** Add the shared photo export path and verify it against the real pair and independent sample references.

### 2026-11-21 - Phase 8B - Implemented full-resolution sky photo export

- **Changed** Added 16-bit sRGB TIFF export with binary coverage, the resolved sky WCS, two tone modes and profile provenance. The desktop and dialog-free commands use the shared tiled renderer. Assigned version `0.1.0b11` for the local handoff.
- **Verified** The initial 43 focused source checks and three native viewport and lifecycle checks passed. The full-size Preserve Tone product had 43,897,047 covered pixels. LibTIFF and an independent interpolation and transfer check measured a maximum error of one UInt16 code over 4,966 covered locations.
- **Related** Q-029 and [desktop and CLI workflow](docs/phase-8.md#8b-export-a-photo-mosaic).
- **Next** Complete the source suite and replay the original owner TIFF workflow and scientific parity checks in the locked Windows package.

### 2026-11-21 - Phase 8B - Checked full-size outputs and corrected compact layout

- **Changed** Moved the band selector to the preview header and show it for multi-band sky projects. The export and settings buttons keep their labels readable at the compact Windows width.
- **Verified** The first bundled CPU, OpenGL and CLI photo exports matched byte for byte. Independent sampling found at most one UInt16 code of error. The Windows compact-layout check passed with a multi-band project, and the two real panels confirmed the corrected single-band layout.
- **Related** [8B workflow](docs/phase-8.md#8b-export-a-photo-mosaic).
- **Next** Rebuild the corrected source and verify the final beta 11 launchers.

### 2026-11-21 - Windows build - Verified beta 11 photo export

- **Changed** Built both launchers from clean commit `e644768177da5013d9aa909621bc38a3d45756ce` using the Poetry lock. Recorded the build time and launcher hashes in the versioned folders.
- **Verified** Both copied native desktops solved the real pair on the second display, built the preview, cancelled and retried the photo export. Their final TIFFs matched the packaged CLI byte for byte and independently reopened. Nine real scientific products matched their reference pixels and masks. The complete source and opt-in native tests passed.
- **Related** Q-029 and [8B local Windows results](docs/phase-8.md#8b-local-windows-package-results).
- **Next** Prepare independent profile and exposure references for 8C. Keep fresh Windows acceptance and redistribution review open.

### 2026-11-22 - Phase 8B follow-up - Implemented adaptive framing and crop editing

- **Changed** Added framing locks, automatic mono fit settings, live sky refresh, masked area subsampling, visible detail and a draggable crop. Manifest version 9 stores adaptive settings when selected. Assigned version `0.1.0b12` for the local Windows handoff.
- **Verified** The focused numerical and native checks covered validity-weighted overview samples, exact detail, crop handles and OpenGL drawing. The existing scientific and project controls passed their focused runs.
- **Related** Q-030 and [ADR-0027](docs/adr/0027-adaptive-sky-preview.md).
- **Next** Verify the original TIFF pair, finish the source suite, and build and check the portable runtime from a clean commit.

### 2026-11-22 - Windows build - Verified beta 12 adaptive preview and crop

- **Changed** Built the versioned Windows launchers from clean commit `99491ad34bbd6cb6469c0f8f7d8bcdf35793baa8` using the lockfile.
- **Verified** The real pair passed native CPU and OpenGL overview, 1:1 detail, crop editing and cancellation on the secondary display. Both desktops and the copied CLI exported the same crop. Its WCS, coverage and preserved-tone codes matched the full reference region. All nine real scientific products matched their references.
- **Related** Q-030 and [beta 12 verification](docs/phase-8.md#8b-adaptive-preview-follow-up).
- **Next** Prepare the 8C profile and exposure references and retain clean-machine acceptance for the release candidate.

### 2026-11-22 - Documentation - Investigated Phase 8B photo export quality, opacity, and seams

- **Changed:** Authored `docs/phase-8-photo-mosaic-findings-and-recommendations.md` detailing the empirical root causes behind the three issues reported by the owner on `GHGH.tiff` (SubIFD coverage mask 1 vs 255 opacity bug in external viewers, severe contrast/color loss from default astronomical preview stretch on pre-processed sRGB files, and hard rectangular seam lines from lack of distance feathering/vignetting correction). Outlined immediate workarounds and an architectural roadmap for Stages 8.1–8.4.
- **Verified:** Validated quantitative metrics across `tests/20.TIF`, `tests/21.TIF`, and `tests/GHGH.tiff` (identifying the +380% background luminance surge under `Use Preview Tone` vs exact preservation under `Preserve Tone`, and the SubIFD binary 1 value causing 0.39% opacity in Photoshop). Verified documentation links and formatting.
- **Related:** Q-029, [ADR-0026](docs/adr/0026-configurable-color-photometry-and-optics.md), and [Investigation Report](docs/phase-8-photo-mosaic-findings-and-recommendations.md).
- **Next:** Implement Stage 8.1 fixes (SubIFD mask 255 opacity and Preserve Tone default) and prototype distance-transform feathering in the tile pipeline.

### 2026-11-22 - Phase 8B - Verified opaque TIFF opening in Photoshop

- **Changed** Recorded the owner's Photoshop verification and revised the photo export priorities in [Q-029](questions_open_topics.md#q-029---configurable-color-photometry-and-optics).
- **Verified** `GHGH.tiff` opened at 100% layer opacity with the RGB channels. The screenshot shows black outside the panel footprints and visible overlap boundaries. With identical WCS and coverage, sampled median code values were 33,410 DN for `Use Preview Tone` and 7,878 DN for `Preserve Tone`.
- **Related** The [8A photo contract](docs/phase-8.md#8a-frozen-photo-export-contract) defines the binary coverage SubIFD. The [initial investigation](docs/phase-8-photo-mosaic-findings-and-recommendations.md) records the opacity hypothesis.
- **Next** Qualify the photo tone default and measure the real overlap before evaluating distance feathering.

### 2026-11-22 - Phase 8B - Implemented preserved tone and transparent photo canvas

- **Changed** Made Preserve Tone the desktop and CLI photo default. Added 16-bit associated alpha derived from coverage and retained beta 11 and 12 photo reopening.
- **Verified** Passed 27 focused source checks, three native Windows checks and the Poetry lock check. Photoshop 27.7 opened a 16-bit RGBA probe and exported a PNG with transparent uncovered pixels and opaque covered black.
- **Related** [ADR-0028](docs/adr/0028-transparent-photo-tiff.md), Q-029 and the owner's full-resolution tone comparison.
- **Next** Verify the clean beta 13 packages with the original TIFFs.

### 2026-11-22 - Windows build - Verified beta 13 transparent photo export

- **Changed** Built and staged the two local Windows launchers from clean commit `7083c6f3b9947ff73c2fda67c7acd3364d10179a` using the Poetry lock. Recorded the build time and launcher hashes in the versioned folders.
- **Verified** The full owner photo matched all earlier Preserve Tone RGB codes and binary coverage through alpha. Photoshop 27.7 opened it with transparency. The copied CPU, OpenGL and console runtimes matched byte for byte on a real footprint crop. The nine scientific products matched their reference samples and masks. The source suite passed 235 checks and three native checks passed separately.
- **Related** [8B beta 13 photo results](docs/phase-8.md#8b-photo-tone-and-transparency-follow-up), [Windows launchers](docs/windows-release.md#verification-status) and Q-029.
- **Next** Establish stellar alignment and background residuals on the real overlap. Use those measurements to evaluate distance feathering.

### 2026-11-22 - Documentation - Reconciled the photo mosaic findings with beta 13

- **Changed** Updated the [investigation report](docs/phase-8-photo-mosaic-findings-and-recommendations.md) with the beta 12 and 13 comparison, current export workflow, and overlap recommendations aligned with the Phase 8 delivery stages.
- **Verified** Checked both TIFF headers, the recorded build and comparison values, and all 15 local links in the report.
- **Related** Q-029 and [ADR-0028](docs/adr/0028-transparent-photo-tiff.md).
- **Next** Measure stellar alignment and background residuals on the original pair before testing distance feathering.

### 2026-11-22 - Phase 8 - Measured the real photo overlap baseline

- **Changed** Added a source diagnostic for held-out stellar alignment, masked sky differences and panel-edge steps. The diagnostic compares the weighted mean with the existing Preserve Tone export.
- **Verified** On the original pair, the reference grid and sampled coverage matched and RGB agreed within one UInt16 code. The held-out P95 was 0.751 px with the saved WCS and 0.662 px with a trial translation. The 32 MiB replay matched the 64 MiB results. The source suite passed 236 checks with two native OpenGL skips. Ruff, scoped mypy, Poetry lock validation and Markdown link checks passed.
- **Related** [Owner overlap baseline](docs/phase-8.md#8b-owner-overlap-baseline) and Q-029.
- **Next** Check spatially distributed residuals against an independent alignment control and prepare the 8C photometry controls.

### 2026-11-22 - Phase 8 - Compared regional stellar alignment on real controls

- **Changed** Added whole-region holdout diagnostics to the overlap tool. The project-only mode reuses a saved sky grid to test geometry without requiring a photo export.
- **Verified** The saved WCS, translation and similarity gave 0.692, 0.713 and 0.757 px P95 on the owner pair. The same-camera PA4 control reached 0.919 px with similarity. The independent ALPACA control gave 0.179 px with the saved WCS, and an independent calculation reproduced its fold results. The owner TIFF retained its sampled coverage and one-code RGB agreement. The project-only replay reproduced the block counts and P95 values. The source suite passed 237 checks with two offscreen OpenGL skips. Ruff, scoped mypy, Poetry lock validation and Markdown links passed.
- **Related** [Spatial holdout and alignment controls](docs/phase-8.md#8b-spatial-holdout-and-alignment-controls) and Q-029.
- **Next** Evaluate candidate WCS against independent catalog stars across both detectors and retain the whole-region comparison before testing a seam blend.

### 2026-11-22 - Phase 8 - Compared WCS candidates with a separate Gaia holdout

- **Changed** Added a source diagnostic for TAN, SIP-2 and SIP-3 with detector-wide Gaia stars held out of the candidate fits. Compare the same fixed overlap positions with the saved WCS.
- **Verified** The native replay reproduced the four saved SIP-3 headers. The SIP-3 refits improved the reserved catalog P95 on all panels and reached 0.700 px and 1.200 px P95 on the two independent overlaps. Both remain above the 0.5 px overlap target. Recorded per-panel and per-region results and checked the original fingerprints. The source suite passed 238 tests with two offscreen OpenGL skips. Ruff, scoped mypy, Poetry lock validation and Markdown links passed.
- **Related** [Gaia holdout for WCS candidates](docs/phase-8.md#8b-gaia-holdout-for-wcs-candidates) and Q-029.
- **Next** Prepare the independent ICC and exposure references for 8C. Reuse the saved geometry comparison when a measured candidate optical calibration is available.

### 2026-11-22 - Phase 8C - Froze color and exposure controls

- **Changed** Added independent matrix ICC patches, profile-assignment cases, and controlled exposure changes on a registered crop of a real TIFF. The exposure fixture keeps original codes, coverage, fit samples and reserved regions available for replay.
- **Verified** Display P3 and Adobe RGB compatible conversions passed the full neutral-ramp and color checks. A separate packaged Windows probe matched the source report. The known gain and offset were verified on 61,057 held-out pixels. The exposure arrays reproduced byte for byte, and an occupied output path preserved the frozen reference. The source suite passed 241 tests with two offscreen OpenGL skips. Ruff, scoped mypy, Poetry lock validation and Markdown links passed.
- **Related** Q-005, Q-029 and [8C frozen references](docs/phase-8.md#8c-frozen-color-and-exposure-references).
- **Next** Wire profile resolution and the matrix path into the shared photo workflow. Retain the exposure controls for the following correction methods.

### 2026-11-22 - Phase 8C - Integrated photo profiles and exposure matching

- **Changed** Added version 10 photo settings, bounded matrix ICC conversion, manual EV, camera metadata normalization and held-out overlap matching to the shared preview and export workflow.
- **Verified** The focused profile, matching and assignment controls passed. The existing preview, desktop, project and CLI regression selection passed 37 checks.
- **Related** [ADR-0029](docs/adr/0029-photo-matrix-color-and-overlap-fit.md) and Q-029.
- **Next** Replay the real exposure controls, verify scientific products, and exercise the beta 14 Windows bundles.

### 2026-11-22 - Phase 8C - Verified beta 14 on local Windows

- **Changed** Built the desktop and console from clean commit `2e39e7908b3f45d5e6258346571a57f45f3aedad` and recorded both launcher hashes. Corrected redirected console output for Unicode panel names.
- **Verified** The source suite passed 248 checks with two offscreen OpenGL skips. CPU and OpenGL on the secondary display and the copied console matched on the matrix ICC control. The full owner photo and nine scientific products matched their references. Ruff, scoped mypy, Poetry lock validation and the launcher checksum checks passed.
- **Related** [8C package results](docs/phase-8.md#8c-local-windows-package-results), Q-005 and Q-029.
- **Next** Prepare the 8D Advanced and optics controls. Track fresh Windows acceptance and native distribution review.

### 2026-11-22 - Phase 8D - Froze the Advanced matching references

- **Changed** Added a reproducible offline comparison of sequential and global fits on a controlled real crop and the PA4 multi-panel chain. Recorded training, selection and final test splits, disconnected behavior and optical calibration intake.
- **Verified** The chain selected Standard, the cycle selected the global plane, and PA4 retained Off. A separate replay produced the same JSON bytes. The 13 focused tests, Ruff, scoped mypy and Poetry lock validation passed.
- **Related** [8D reference results](docs/phase-8d.md), Q-029 and the native-scale Gaia holdout.
- **Next** Qualify a positive independent network for the production fit and obtain detector-matched optical calibration.

### 2026-11-22 - Phase 8D - Screened independent mosaic exposures

- **Changed** Added a saved-project input to the offline comparison. Prepared four public Nocturne M31 exposures with local SIP-3 solutions and three native-size RGB TIFFs.
- **Verified** M31 raw B–C and B–D overlap P95 passed 0.5 px. All three native-size RGB overlaps exceeded 0.5 px. Both global candidates lacked rank and the comparison retained Off. The 15-panel PA4 screen found no qualifying link. The RGB pilot and frozen PA4 report reproduced. Eight focused tests, Ruff, scoped mypy and Poetry lock validation passed.
- **Related** [Independent M31 candidate](docs/phase-8d.md#independent-m31-candidate) and Q-029.
- **Next** Evaluate separate pointing stacks for better geometry and photometric support, then qualify the positive Advanced case.

### 2026-11-22 - Phase 8D - Prepared three independent M31 pointing groups

- **Changed** Selected eight exposures per pointing and saved the source and WCS evidence under `output/phase8d-candidates/nocturne/stacks/`.
- **Verified** The 24 distinct exposures passed catalog and field-edge validation. The selection records their archive CRC32 and source SHA-256. Eight focused regression tests passed.
- **Related** [Separate pointing stacks](docs/phase-8d.md#separate-m31-pointing-stacks) and Q-029.
- **Next** Check the three stack products and replay the frozen overlap comparison.

### 2026-11-22 - Phase 8D - Verified three independent M31 stacks

- **Changed** Published three local RGB stacks with coverage masks and a comparison project. Each uses eight unique validated exposures.
- **Verified** All three overlaps passed the geometry target. The final mean RGB P95 was 0.00072324 with Off and 0.00068827 with Standard. The frozen selection retained Off. Input checksums, independent TIFF verification, the exact comparison replay and eight focused regression tests passed.
- **Related** [M31 pointing-stack results](docs/phase-8d.md#separate-m31-pointing-stacks) and Q-029.
- **Next** Find calibrated, independently exposed RGB panels with a measurable photometric difference and comparable stellar flux for the positive Advanced case.

### 2026-11-22 - Phase 8D - Compared independent calibrated SDSS scans

- **Changed** Prepared three independently calibrated RGB panels each for M2 and M77. Added an optional comparison of global backgrounds at fixed unity gain.
- **Verified** All M2 overlaps passed geometry. The free-gain fit improved the final overlap P95 at the cost of stellar flux. Fixed-gain fits selected Off in both fields. The current Standard CLI reproduced a low inferred gain on M2. Nine focused tests, the frozen PA4 replay, Ruff, scoped mypy and Poetry lock validation passed.
- **Related** [Calibrated SDSS results](docs/phase-8d.md#independent-calibrated-sdss-panels) and Q-029.
- **Next** Qualify stellar constraints on gains before integrating Advanced. Use the calibrated network as a regression for sky-only gain bias.

### 2026-11-22 - Phase 8D - Qualified an offline stellar gain check

- **Changed** Added an optional guard that screens gains with matched stellar apertures on selection blocks and reports separate final stellar scores. It can audit gains from a current Standard CLI export.
- **Verified** SDSS M2 rejected the Standard and global gain candidates. M31 retained Off. The wider owner crop recovered both injected gain cases with final stellar median errors within 1%. The M2 replay and frozen PA4 report matched byte for byte. Sixteen focused tests, Ruff, scoped mypy and Poetry lock validation passed.
- **Related** [Stellar gain qualification](docs/phase-8d.md#independent-stellar-gain-qualification) and Q-029.
- **Next** Integrate the guard with bounded independent sampling and verify the shared Standard fallback. Advanced still needs a positive independently exposed network and measured optics.

### 2026-11-22 - Phase 8D - Integrated stellar gain validation into Standard

- **Changed** Standard now checks independent detector apertures after its RGB residual check. It retains an accepted offset or identity after a stellar veto and reports rejected gains even when another peer supplies the final correction.
- **Verified** The source M2 export kept unity gains and the matched owner crop recovered 1.25 with embedded sRGB, a matrix ICC profile and the masked contamination control. The 8 MiB source check retained Off when the star scan could not fit. The full suite passed 254 tests offscreen and the two OpenGL skips passed in a separate native run. Ruff, scoped mypy and Poetry lock checks passed. The clean beta 15 build matched source output on copied console and native CPU and OpenGL desktop checks. The version and launcher checksums matched both build records.
- **Related** [Production Standard integration](docs/phase-8d.md#standard-photo-gain-integration), ADR-0030 and Q-029.
- **Next** Run a positive independent-exposure Advanced comparison with stellar, diffuse and coverage acceptance. Measured optical calibration remains open.

### 2026-11-23 - Phase 8D - Measured the original background differences on SDSS scans

- **Changed** Added an offline diagnostic that restores the archived sky on the calibrated M2 and M77 scans. It applies the frozen overlap comparison and audits sampled coverage, relative diffuse residuals and reserved stellar apertures against the sky-subtracted frames.
- **Verified** Both reports and the frozen PA4 report replayed byte for byte. M2's final mean RGB P95 fell 43.5% with Standard and another 0.036% with the unity-gain global plane. The sampled coverage masks matched and the largest per-panel stellar aperture error P95 was 0.741% across 233 apertures. The offscreen source suite passed 250 tests with six skips. The new interpolation test passed in the seven-test focused run. Ruff, scoped mypy and the Poetry lock check passed.
- **Related** [Restored SDSS sky results](docs/phase-8d.md#restored-sdss-sky-backgrounds) and Q-029.
- **Next** Find independently exposed data with compatible sky colors and stronger spatial variation for the linked Advanced check. Measured optical calibration remains open.

### 2026-11-23 - Phase 8D - Screened Origin exposures and a measured detector flat

- **Changed** Acquired the public M51 and M37 OriginStack sessions. Validated seven independent exposures per session and compared two time-spaced triplets. Prepared the M37 detector flat with two pedestal assumptions and retained the signed dark-subtracted sample scale.
- **Verified** Both triplets retained Standard. The global plane improved final mean RGB P95 by 0.20% and 0.26%, below the frozen margin. M37 preserved the binary detector masks and WCS and matched 1,003 CFA samples per variant within one code. Two to three final apertures per edge crossed at least a 1% measured response difference and the resulting flux changes were mixed. All four overlap reports and the detector audit replayed byte for byte. Seven focused tests, Ruff, Poetry lock validation and local Markdown links passed.
- **Related** [Origin controls](docs/phase-8d.md#origin-broadband-exposures-and-detector-flat) and Q-029.
- **Next** Find an independently exposed network with more spatial sky variation and obtain a measured flat reference with larger detector shifts and matched additive calibration.

### 2026-11-23 - Phase 8D - Replayed three dithered NIRCam detector flats

- **Changed** Added a bounded offline reference for three NRCB2 F150W rate/cal pairs and their matched CRDS flat. The diagnostic includes independent archive parity, native geometry and reserved aperture measurements for one and two flat applications.
- **Verified** All 12,327,893 valid samples, three masks and both propagated variance planes matched the archive exactly. The stellar geometry P95 was 0.206–0.313 px at median detector shifts of 340–680 px. The largest-shift edge improved P95 from 7.70% to 5.54% for eight stars with at least 1% measured response contrast. The full-aperture result was mixed across edges. A separate replay matched the report byte for byte. Eight focused tests, Ruff, scoped mypy, Poetry lock and local Markdown links passed.
- **Related** [NIRCam flat reference](docs/phase-8d.md#nircam-dithered-detector-flat-reference) and Q-029.
- **Next** Retain the exact detector replay and qualify on-sky repeatability with higher-signal broadband apertures and stronger measured response contrast. Advanced still needs a positive independent-exposure network.

### 2026-11-23 - Phase 8D - Measured the flat across six NIRCam F200W dithers

- **Changed** Pinned six NRCB4 F200W rate/cal pairs and their detector flat. Added an aperture S/N check using the rate uncertainty plane and report counts for weak photometric overlaps.
- **Verified** All 24,940,290 valid samples, six masks and both variance planes matched the archive exactly. Ten overlaps passed the geometry target. One flat application reduced final flux P95 on all four overlaps with a supported scale to 0.82%–2.58%. The F150W and F200W reports replayed byte for byte. The offscreen suite passed 253 tests with six skips. The final 8D selection passed ten focused tests. Ruff, scoped mypy, Poetry lock and local Markdown checks passed.
- **Related** [F200W dither results](docs/phase-8d.md#nircam-f200w-large-dither-flat-reference) and Q-029.
- **Next** Obtain a matched visible-band flat and more reserved high-signal stars crossing strong response differences. The F200W pairs supplied three to seven final apertures each. Continue screening for a positive independent Advanced network.

### 2026-11-23 - Phase 8D - Screened calibrated M8–M20 stacks and twelve SDSS scans

- **Changed** Calibrated 15 public OSC exposures and built three disjoint time-ordered stacks. Added optional spatial and color diagnostics for the frozen overlap comparison. Screened the observed sky models from 12 separate SDSS scans with the existing fit and selection limits.
- **Verified** The three stacks passed native geometry at 0.079–0.110 px P95 and retained Off. The best SDSS RGB sky-only plane improved 4.15%, below the 15% gate. The r-band check met the sky-only gate on 217 cycles and still fell short on the full scene. TIFF samples, masks and corner coordinates checked out. Both SDSS screens, the M8–M20 report and frozen PA4 report replayed byte for byte. The source suite passed 255 tests with six skips. Ruff, scoped mypy and Poetry lock validation passed.
- **Related** [M8–M20 results](docs/phase-8d.md#calibrated-m8m20-exposure-sequence), [expanded SDSS screen](docs/phase-8d.md#expanded-sdss-m2-sky-screen) and Q-029.
- **Next** Screen a wider or multi-session RGB network with stronger measured near-neutral spatial variation and comparable stellar profiles.

### 2026-11-23 - Phase 8D - Bounded linked RGB corrections and screened M51 geometry

- **Changed** Added an opt-in pooled RGB P95 lower bound to the offline overlap and restored-sky diagnostics. Applied it to the M8–M20 stacks and restored SDSS sky controls. Screened fixed groups of public Bath M51 red and green exposures with the existing Gaia and native overlap gates.
- **Verified** The bound excluded 125 of 216 SDSS M2 sky-only cycles at the frozen plane margin. The M51 red triplet reached 1.036–1.243 px native overlap P95 and missed the 0.5 px target. The five new reports and the frozen PA4 report replayed byte for byte. The offscreen source suite passed 257 checks. Four OpenCV-dependent and two native OpenGL checks skipped. Ruff, scoped mypy and Poetry lock validation passed.
- **Related** [Linked offset results](docs/phase-8d.md#linked-additive-correction-limits), [M51 geometry intake](docs/phase-8d.md#bath-m51-geometry-intake) and Q-029.
- **Next** Screen a wider or multi-session RGB network at native scale and compare the accepted cases on reserved stellar, diffuse and coverage measurements.

### 2026-11-23 - Phase 8D - Acquired and documented a reusable public observation library

- **Changed** Downloaded 6.35 GiB of original captures, calibration and integrated masters from five providers. Added a pinned manifest and restore command, two wide-angle TIFF sequences, and sample-preserving TIFF derivatives of the four Nocturne RGB FITS cubes. Recorded the eligibility of documented processed panels for Phase 8D.
- **Verified** All 20 original hashes, ten ZIP CRC checks and four publisher hashes passed. Seven nightscape and four Nocturne derived TIFF checksums reproduced. Fourteen RGB center tiles reopened. The compressed Tulip read passed at 128 MiB. Two downloader tests, Ruff, scoped mypy and Poetry lock validation passed.
- **Related** [Public observation library](docs/public-test-data.md), Q-009 and Q-029. The unmasked wide-angle solve returned one rejected candidate and six timeouts.
- **Next** Prepare independent MOANA RGB stacks for geometry and brightness screening. Recheck nightscapes with sky masks and pointing hints.

### 2026-11-23 - Phase 8D - Tested independent MOANA RGB and masked Nightscape panels

- **Changed** Verified the 20 original archive files and reused the seven Nightscape TIFFs. Prepared four disjoint linear Float32 RGB stacks from 35 separate 120 s MOANA exposures with the supplied RGB flats and 120 s dark. Retained the observed sky levels. Retried the wide-field solves with sky masks and directions from smaller sky windows.
- **Verified** All MOANA edges met the 0.5 px geometry gate. The Standard-style fit improved mean RGB P95 by 6.13% in selection and 10.06% in final blocks. The Advanced plane improved final P95 by 0.085% over Standard and missed its selection margin. The stellar guard supported Standard. Coverage stayed identical on the comparison lattice. One Nightscape crop passed, and the seven full-field candidates failed at 2.58–6.87 px P95 overall. Provisional same-series overlap P95 was 2.91–4.73 nominal native px. Fourteen focused archive, photometry and geometry tests passed. Both MOANA reports replayed byte for byte. All original archive hashes verified again afterward.
- **Related** Q-009, Q-016 and Q-029. Preparation settings, source hashes, runnable commands and reports are in `output/phase8d-public-validation-20261123/README.md`.
- **Next** Retain MOANA as an independent Standard control. Qualify Advanced on another geometry-approved RGB network. Revisit wide-angle catalog validation with measured lens geometry or seeds distributed across the masked detector.

### 2026-11-23 - Phase 8D - Replayed the MOANA Standard control

- **Changed** Reused the four saved 120 s Lagoon Nebula stacks in a new follow-up output directory.
- **Verified** Both native geometry and photometry reports matched the earlier run byte for byte. All six edges passed at 0.193–0.408 native px P95. Standard passed the stellar guard and improved final mean RGB P95 by 10.06%. The 14 focused tests passed.
- **Related** Q-029. The replay is in `output/phase8d-validation-followup-20261123/moana-standard/`.
- **Next** Use the same frozen thresholds for the separate M33 observations and continue the 35 mm Nightscape evaluation under Q-016.

### 2026-11-23 - Phase 8D - Refit the full 35 mm Nightscape geometry

- **Changed** Built regional Gaia correspondences on all three masked TIFFs, compared the measured Sigma Lensfun profile and fit regularized detector-wide SIP models from training stars.
- **Verified** All three selected mappings passed catalog validation at 0.490–0.591 px overall and 0.489–0.537 px at the edge. The additional Gaia audit passed the per-frame gates. Pair 2–3 reached 0.482 native px on the primary final stars. All three pairs exceeded 0.5 px on the extra stars. The measured profile fell short of the catalog limits.
- **Related** Q-016 and the [35 mm measurements](docs/phase-8d.md#35-mm-nightscape-field-wide-gaia-refit).
- **Next** Investigate the overlap residuals on the wider star sample and repeat the regional checks on the 20 mm sequence.

### 2026-11-23 - Phase 8D - Measured independent M33 RGB networks

- **Changed** Prepared five signed Float32 RGB panels from 45 catalog-validated 60 s exposures across two pointings and four UTC nights. Checked legacy orientation against dark hot pixels and kept the measured sky.
- **Verified** M33 pointing 2 met native geometry at 0.196–0.237 px P95 on 103–116 high-signal final stars per edge. Both networks advanced past the linked offset bound and retained Off after the frozen checks. The free-gain cycle offset improved final RGB P95 by 13.74% versus Standard and failed stellar support. Final diffuse measurements and coverage were recorded. Both photometry reports replayed byte for byte.
- **Related** Q-009 and Q-029. [M33 source and audit notes](docs/phase-8d.md#moana-standard-replay-and-independent-m33-observations). The local run is in `output/phase8d-validation-followup-20261123/`.
- **Next** Retain M33 as a stellar-veto control and find a positive Advanced case. Keep the visible-band optical calibration and Windows delivery gates open.

### 2026-11-23 - Phase 8D - Audited Nightscape overlap tails at both focal lengths

- **Changed** Retained the accepted 35 mm WCS and measured flux, native stellar shape and detector-position associations on disjoint Gaia matches. Applied regional training and selection to all four 20 mm frames.
- **Verified** At 35 mm the outer radius stratum gave 1.045–1.349 px P95, higher than the 0.692–0.876 px middle stratum. More elongated stellar pairs had larger tails on all three overlaps. At 20 mm all four WCS fits passed the two masked Gaia holdouts. Their overlap P95 was 0.606–0.896 px and 0.742–0.966 px on the two samples. The audits and WCS outputs reproduced.
- **Related** Q-016. [35 mm residual audit](docs/phase-8d.md#35-mm-overlap-tails-on-independent-gaia-stars) · [20 mm validations](docs/phase-8d.md#20-mm-nightscape-regional-gaia-validation)
- **Next** Investigate repeatability across detector radii and centroid estimation for the elongated profiles before treating either series as a robust native overlap control.

### 2026-11-23 - Phase 8D - Screened an independent Pleiades RGB network

- **Changed** Froze the stellar quality and spatial splits before new final scores. Prepared five disjoint native stacks from 30 validated Seestar exposures and selected the geometry-qualified triplet from training and selection data.
- **Verified** Three final edges reached 0.135–0.149 px P95. The linked-offset pre-screen admitted both fixed-gain fits. The plane improved selection by 0.56% versus Off and missed its 15% gate. Both free-gain models missed the 0.015 rank limit. Off was retained. The diffuse, stellar and coverage reports, Lagoon Standard control and M33 stellar veto replayed byte for byte.
- **Archive screen** The NGC 1087 Stripe 82 screen reached a maximum spatial-span to color-floor ratio of 0.260 across 91 pairs. The sky-only screen replayed byte for byte. Fifteen focused tests and the Poetry lock check passed. [Archive screen](docs/phase-8d.md#stripe-82-gradient-intake)
- **Related** Q-029 and the [Pleiades measurements](docs/phase-8d.md#independent-pleiades-spatial-background-screen).
- **Next** Retain the five-stack spatial screen and the independent native geometry reference. The positive Advanced gate remains open.

### 2026-11-23 - Phase 8D - Validated Nightscape centroids against SEP

- **Changed** Compared alternative centers on the same Gaia identities with fixed WCS and sky masks. Froze the 35 mm elliptical moment blend on selection stars and refit both focal lengths using training stars only.
- **Verified** The 35 mm larger holdout's fixed-WCS mean pair P95 increased by 0.05054 px. Refitted whole-mask Gaia P95 exceeded 1.0 px on two frames at each focal length. All edge scores met 1.5 px. The 35 mm SEP 2–3 pair reached 0.482/0.459 native px on the primary stars and 0.930 px in the larger direction on the additional sample. No alternative pair met 0.5 px.
- **Evidence** Replayed all 7,790 held-out frame measurements, verified unchanged source and reference inputs, and passed 32 targeted tests and the Poetry lock check. The run is in `output/phase8d-nightscape-centroids-20261123/`. [Phase 8D notes](docs/phase-8d.md#nightscape-validation-of-elongated-star-centers)
- **Next** Keep Q-016 open for low-S/N and elongated profiles, measured lens geometry and a repeatable overlap result.

### 2026-11-23 - Phase 8D - Measured visible-band flat repeatability

- **Changed** Audited twelve fixed-WCS MOANA Lagoon exposures and their 120 s dark and RGB flats. Compared zero, one and two flat applications on MOANA and three documented HST F606W dithers using training-only exposure scales.
- **Verified** Ten of eighteen MOANA pairs and two of three HST pairs passed native geometry and sample support. Both series preserved their native masks and sampled footprints. No supported full-sample aperture P95 met 1%. Single-application diffuse differences improved on eleven MOANA pairs and two HST pairs.
- **Evidence** Both measurement reports replayed byte for byte. Seventeen focused source tests and the Poetry lock check passed. The sources and commands are in `output/phase8d-visible-flat-20261123/`. [Phase 8D results](docs/phase-8d.md#visible-band-flat-field-validation)
- **Next** Track MOANA's unresolved bias history and obtain stronger documented visible response support under Q-029.

### 2026-11-24 - Phase 8D - Screened visible dithers before raw calibration

- **Changed** Screened nine F438W exposures of 47 Tuc and nine F621M exposures of Omega Centauri with archive WCS and the applicable measured CRDS flat. Selected three F438W exposures using training response support. The Omega Centauri sequence supplied no apertures that met the frozen quality filters.
- **Verified** The selected pairs cover 48.13%–56.99% of the smaller WCS footprint and reach training geometry P95 of 0.065–0.085 px. The strongest link moves same-chip stars by 2,051 px on median. It has 99 of 135 common high-signal stars crossing 2% response and 54 crossing 3%. The reserved counts are 25 and 12.
- **Related** Q-029. The pre-calibration selection and per-pair counts are in `output/phase8d-visible-flat-20261124/screen/prescreen.json`.
- **Next** Replay bias and dark subtraction from the three RAW products and measure the fixed reserved sample across zero, one and two flat applications.

### 2026-11-24 - Phase 8D - Measured the F438W flat from bias- and dark-corrected RAW

- **Changed** Produced pre-flat detector images for the selected triplet with the archive's CALWF3 3.7.3 and CRDS bias and dark references. Applied zero, one and two flat divisions with fixed WCS, masks and training-only exposure scales.
- **Verified** Once matches the archive on all 50,225,160 valid detector samples within tolerance. All three held-out pairs pass geometry at 0.054–0.086 px P95 and preserve native and sampled coverage. The strongest ≥3% response subset improves from 1.388% to 1.112% and its five S/N ≥ 300 stars reach 0.666%. Complete test sets miss 1%. Once changes diffuse contrast by −7.50% to +1.62% and improves peer P95 on two pairs.
- **Evidence** The PowerShell replay matched 113 JSON files, nine masks and 18 pre-flat detector planes. It recomputed the flux scores on 122 reserved memberships. Prior F606W and MOANA hashes, thirteen focused source tests and the Poetry lock check passed.
- **Related** Q-029 and the [F438W RAW results](docs/phase-8d.md#f438w-wide-dithers-from-raw). The source identities, detector masks, aperture and diffuse measurements and reproduction are in `output/phase8d-visible-flat-20261124/`.
- **Next** Retain the previous F606W and MOANA references. Probe the full-sample aperture tails on a documented CTE-corrected or separate visible sequence. The production optics gate remains open.

### 2026-11-24 - Phase 8D - Matched the F438W CTE archive products

- **Changed** Matched all three 47 Tuc exposures to the public CALWF3 FLC entries in MAST and downloaded their detector products and the named CTE references to a separate run directory.
- **Verified** The FLC headers record `PCTECORR=COMPLETE`, CALWF3 3.7.3 and the same F438W flat as the FLT counterparts. The observation identities, archive object metadata and source hashes are recorded in `output/phase8d-visible-flat-cte-20261124/archive-lookup.json`.
- **Related** Q-029 and the [earlier F438W RAW check](docs/phase-8d.md#f438w-wide-dithers-from-raw).
- **Next** Replay pixel CTE and additive calibration from RAW, then compare the fixed held-out stars and diffuse regions across the flat modes.

### 2026-11-24 - Phase 8D - Replayed F438W pixel CTE from RAW

- **Changed** Produced CTE-corrected pre-flat detector files from the three original RAW exposures using the archive CALWF3 version and CRDS references. Reused the frozen stellar split and compared both calibration branches across Off, Once and Twice on common valid native support.
- **Verified** Once matches every valid FLC detector sample within tolerance. Both geometry checks pass the 0.5 px gate on all three pairs. Pooled Once P95 moves from 6.664% to 6.619% with CTE and all full pair samples miss 1%. The clear-core sample also misses 1%. All modes preserve common native and sampled sky support.
- **Evidence** The repeat fetch and replay matched four numerical JSON files, 15 mask files and 18 CTE pre-flat planes. The verification recovered training scales and scores on all 122 test memberships and confirmed hashes of 135 earlier files. Thirteen focused Phase 8D tests and Ruff passed.
- **Related** Q-029 and the [F438W CTE results](docs/phase-8d.md#f438w-pixel-cte-follow-up). The [run report](output/phase8d-visible-flat-cte-20261124/README.md) records aperture tails, diffuse measurements and repeat commands.
- **Next** Keep the full-sample visible flat gate open and recheck it on an independently calibrated sequence with stronger common aperture support.

### 2026-11-24 - Phase 8D - Locked an independent F606W flat comparison

- **Changed** Screened 34 public WFC3/UVIS FLCs with their native WCS and named pixel flats. Chose the 11444 LMC visit from selection-block geometry, response counts and enrollment. Locked four wide-dither exposures, a same-configuration 47 Tuc repeat pair, and all star memberships before final scoring.
- **Verified** The largest retained dither has 43 common S/N ≥ 100 stars, with 21 crossing 2% response and seven crossing 3%. The small-shift pair has 18 selection stars, 17 crossing no more than 0.5% response. The 300 S/N pilot did not provide the 15-star test floor on the LMC pairs.
- **Related** Q-029. The [prescreen](output/phase8d-visible-flat-independent-20261124/final-screen/prescreen.json) and [locked selection](output/phase8d-visible-flat-independent-20261124/locked/selection.json) record the comparison.
- **Next** Replay bias, dark and pixel CTE from the selected RAW products and score all six LMC overlaps and the repeat.

### 2026-11-24 - Phase 8D - Measured the independent F606W flat control

- **Changed** Replayed pixel CTE, overscan, bias and dark from six 11444 RAW files. Compared Off, Once and Twice on the frozen stars and common detector and sky support.
- **Verified** Once matches all 100,351,695 valid archive samples within tolerance. All six LMC pairs pass native geometry and preserve coverage. Every full-sample Once P95 exceeds 1%, and four pairs fall below the stellar support floor. The same-configuration repeat gives 1.871% Once P95 with a 0.166% median response change. Diffuse brightness and contrast were measured in the fixed source-masked regions.
- **Evidence** The numerical replay matches eight JSON reports and 19 masks. The F438W CTE regression reproduces four reports and 15 masks, and all 177 protected evidence hashes match. Thirteen focused tests, Ruff and the Poetry lock check passed.
- **Related** Q-029 and the [F606W results](docs/phase-8d.md#independent-lmc-f606w-flat-replay). The [run folder](output/phase8d-visible-flat-independent-20261124/README.md) records sources, commands and measurements.
- **Next** Retain F606W as an independent visible detector and repeatability reference. Keep the full-sample flat qualification open.

### 2026-11-24 - Phase 8D - Reproduced the 47 Tuc F606W repeatability tail

- **Changed** Replayed the frozen 14 test and 73 training apertures on the `zxq–zzq` detector pair. Recorded local annulus, neighbors, profile width and the effect of the training scale for each test star.
- **Verified** The Once errors above 1% are −1.045%, −2.785% and −1.379%. The training ratio changes absolute P95 from 1.709% to 1.871%. The largest error has a high S/N and ordinary annular scatter. A different tail star has the strongest annular asymmetry near a bright neighbor.
- **Related** Q-029 and the [per-star diagnosis](output/phase8d-f606w-repeatability-20261124/diagnosis.json).
- **Next** Complete the blind small-shift FLC archive screen. Freeze the independent exposures and memberships before comparing the annulus median and one robust sky plane in selection blocks.

### 2026-11-24 - Phase 8D - Froze an independent F606W repeat

- **Changed** Screened public FLCs from the GO-12379 47 Tuc CTE monitor. The complete-tap pilot could enroll only 5–11 stars per matching visit 07 exposure. Before flux scoring, applied the 10 px aperture to paired valid native offsets with clear 3 px cores, at least 98% aperture weight and 90% annulus taps.
- **Verified** Three independent 348 s exposures supply 96, 102 and 95 test stars over 42, 43 and 43 spatial blocks on the three links. Selection native P95 is 0.018–0.019 px. Source hashes, rules and all spatial memberships were locked before selection flux or test scoring.
- **Related** Q-029 and the [frozen repeat](output/phase8d-f606w-repeatability-20261124/frozen/lock.json).
- **Next** Fit the per-pair scales using training stars. Make the sky-method decision on selection blocks before scoring the frozen test apertures.

### 2026-11-24 - Phase 8D - Measured the independent F606W repeat

- **Changed** Used the three frozen FLCs to compare the 10 px annulus median and one robust sky plane on paired valid native taps. Each scale uses training stars only. Selection retained the median.
- **Verified** The three links pass geometry at 0.019–0.035 px P95 in both directions. Their median-method flux P95s are 3.952%, 5.107% and 4.086%, with 26, 30 and 22 stars above 1%. The prescreen, memberships and individual measurements replay exactly. An independent audit recomputed all 293 test memberships. Four earlier F606W and F438W numerical references reproduced, and 13 focused tests and the Poetry lock check passed.
- **Related** Q-029 and the [measurement, source and replay record](output/phase8d-f606w-repeatability-20261124/README.md).
- **Next** Investigate the small-shift flux tail before the conditional 2% and 3% wide-dither prescreen. Use the complete held-out flux P95 as the gate.

### 2026-11-24 - Phase 8D - Measured aperture profiles on the opened F606W controls

- **Changed** Measured cumulative 3, 5, 7 and 10 px apertures on the fixed centers and common valid pixels of the 47 Tuc pair and the GO-12379 triangle. Recorded ERR, sky quadrant sensitivity and directional wing changes.
- **Verified** The 47 Tuc 10 px error replay agrees within 0.000002 percentage points and the triangle agrees within 1e-12. T09 shifts by +1.819 percentage points in the 5/10 flux fraction. Eighteen distinct triangle stars also meet the frozen profile evidence rule. The prior F606W and F438W numerical replays pass.
- **Related** Q-029 and the [aperture profile diagnosis](output/phase8d-f606w-profiles-20261124/diagnostic/summary.json).
- **Next** Freeze the separate visit 07 group and train the one position-dependent 5-to-10 px correction for selection.

### 2026-11-24 - Phase 8D - Froze the separate Visit 07 profile repeat and decided the method

- **Changed** Screened all 21 pairs from seven unscored Visit 07 FLCs. Excluded the previously opened test stars by archive sky position and froze `ibnh07nvq`, `ibnh07nzq` and `ibnh07obq` with separate training, selection and test blocks.
- **Verified** Each frozen link contains 78–92 test stars in 42–45 blocks. The nearest new test appearance is 0.777 arcsec from any earlier exclusion, against the 0.30 arcsec limit. The 5-to-10 px fit reduced pooled selection P95 from 3.406% to 2.036%. It raised P95 on `nvq–nzq` from 3.450% to 3.471%, so selection retained 10 px before test scoring.
- **Related** Q-029, the [exposure and membership lock](output/phase8d-f606w-profiles-20261124/frozen/lock.json) and the [selection decision](output/phase8d-f606w-profiles-20261124/method-selection/method.json).
- **Next** Apply the frozen decision to all test blocks and compare the flux tails with ERR, local sky and directional wing changes.

### 2026-11-24 - Phase 8D - Scored the independent F606W profile repeat

- **Changed** Opened all 258 fixed test memberships after selection. Compared the retained 10 px measurement with the one spatial 5-to-10 px candidate and measured the profile, sky and ERR contributions on common support.
- **Verified** All three links pass both geometry directions at 0.017–0.026 px P95. Full-sample 10 px flux P95 is 2.350%–4.337% and the corrected 5 px scores are 1.764%–2.531%. Wing asymmetry has Spearman ρ 0.539 with a 95% sky-block interval of 0.408–0.644. The main and tail-pixel reports replayed, as did the earlier F606W and F438W references. Thirteen focused tests, Ruff, Poetry lock validation and local Markdown links passed.
- **Related** Q-029 and the [profile repeat, measurements and commands](output/phase8d-f606w-profiles-20261124/README.md).
- **Next** Inspect repeated asymmetric wings and localized flagged or unflagged signal on independent native data. The wider-shift prescreen remains deferred until every held-out link passes the full-sample 1% flux gate.

### 2026-11-24 - Phase 8D - Reviewed the next F606W investigation

- **Checked** Compared the Visit 07 per-link scores with the [profile repeatability record](docs/phase-8d.md#f606w-aperture-profile-repeatability). The selected 10 px aperture exceeds the 1% target on all three links.
- **Next** Under Q-029, check whether the localized wing signal follows the star, a neighbor or detector coordinates on independent small-shift F606W observations. Keep the existing test memberships for diagnosis and reserve fresh stars for validation.

### 2026-11-24 - Phase 8D - Replayed and localized the Visit 07 F606W residual

- **Changed** Recorded the native SCI, ERR, science DQ, flat DQ and neighbor locations for the target and two comparison stars. The first archival candidate triangle failed the charge-injection check. The replacement uses no-injection GO-12379 observations from Visits 08, 11 and 13.
- **Verified** The fresh replay audits all 258 Visit 07 test memberships and reproduces the native tail-pixel report byte for byte. The offset (−3, +1) supplies +13.43 and +13.50 percentage points in the two links to `ibnh07obq`. The sky and detector predictions round to the same pixel in both peers.
- **Related** Q-029, the [Visit 07 replay audit](output/phase8d-f606w-profiles-q029-replay-20261124/verification.json) and the [independent measurement protocol](output/phase8d-f606w-native-20261124/protocol.md).
- **Next** Freeze the independent memberships and exact common support before fitting training scales and opening the test fluxes.

### 2026-11-24 - Phase 8D - Tested F606W residuals across independent visits

- **Changed** Locked the three archive FLCs, sky exclusions, paired native masks and block roles before photometry. Fitted scales on training stars and measured all 95 test memberships. Traced the opened target on UVIS1 and the original pixel on UVIS2 as a separate diagnostic.
- **Verified** All three pairs pass both geometry directions at 0.049–0.063 px P95. Their 10 px P95 values are 6.049%, 5.932% and 4.680%, with 13, 9 and 10 stars above 1%. The original excess is exposure-specific at the measured amplitude. One fresh star has an exposure-local impulse in a post-score check and significant residual wings outside its patch. The wider-dither screen remains deferred. The independent replay reproduces nine files byte for byte and matches the numerical summaries and native trace. The earlier reference replays, 13 focused tests, Ruff and Poetry lock validation pass.
- **Related** Q-029 and the [native evidence, audit and repeat commands](output/phase8d-f606w-native-20261124/README.md).
- **Next** Test whether a local F606W PSF fitted on training stars predicts the distributed wing residual on a separate same-configuration repeat.

### 2026-11-24 - Phase 8D - Froze the local F606W PSF experiment

- **Changed** Froze the unscored 30 s no-injection GO-12379 FLCs `ibnh08hrq`, `ibnh11c0q` and `ibnh13hgq`. Excluded earlier test stars and locked the matched centers, native support, block roles and same-chip PSF neighbors.
- **Verified** All three prescreened links have 36–45 test stars in 25–29 blocks after local support cuts. The six training libraries contain 100–123 distinct detections per exposure and chip. Before test scoring, selection fixed the 700 px PSF challenger and the train-only scales. The zero-change reference had lower mean relative error on selection.
- **Related** Q-029, the [frozen rules](output/phase8d-f606w-local-psf-20261124/protocol.md) and the [selection decision](output/phase8d-f606w-local-psf-20261124/primary/selected/decision.json).
- **Next** Score both rings and the unchanged 10 px aperture on every fixed test star.

### 2026-11-24 - Phase 8D - Scored the independent local F606W PSF

- **Changed** Compared the frozen train-only PSF with a zero-change reference on all 117 test memberships. Repeated the comparison outside the native 3 × 3 peak patches and retained the existing full-sample 10 px aperture score.
- **Verified** The 3–5 px magnitude and direction criteria pass on two links. No pair supports the 5–10 px ring. The first two outside-patch inner-ring MAE gains are 28.6% and 24.3%, with intervals spanning zero. Both geometry directions pass on every pair, with aperture P95s of 2.403%, 1.752% and 2.325%. The fresh replay matches 13 evidence files and both numerical summaries. Thirteen focused tests, Ruff and the Poetry lock check pass.
- **Related** Q-029 and the [results, data identities and rerun](output/phase8d-f606w-local-psf-20261124/README.md).
- **Next** Test a phase-resolved empirical PSF in the 5–10 px ring on one independent no-injection F606W repeat with enough bright reserved stars.

### 2026-11-24 - Phase 8D - Froze the F606W within-pixel PSF comparison

- **Changed** Sealed four unscored 348 s Visit 07 frames, six pairs, common masks, sky-block roles and same-chip donor support. Fixed the previous local model at 700 px and added only the fitted within-pixel x/y slopes to the challenger.
- **Verified** The reserved samples contain 32–41 stars per pair that meet the 0.50-point outer-ring precision proxy, against a floor of 15. The nearest test appearance to previously opened stars is 1.305 arcsec. The final freeze removed an extra precision requirement on the descriptive selection blocks before any selection or test wing difference was calculated. All six membership files and the donor bank match the initial screen byte for byte.
- **Related** Q-029 and the [protocol and initial screen](output/phase8d-f606w-phase-psf-20261124/protocol.md).
- **Next** Check both PSFs and the unchanged 10 px aperture across all six test pairs and reproduce the evidence in a second destination.

### 2026-11-24 - Phase 8D - Scored the independent F606W within-pixel PSF

- **Changed** Compared the previous local PSF, its within-pixel x/y-slope extension and zero change on all 357 frozen memberships. Scored both rings, the sensitivity outside the native 3 × 3 patch and the unchanged 10 px aperture.
- **Verified** On all six links the x/y slopes increase 5–10 px MAE against both comparisons, with paired 95% gain intervals below zero. Well-signed counts are 4–8 per pair. Both geometry directions pass, and all full-sample aperture P95 values exceed 1%. The separate rerun matches 21 evidence files and both numerical summaries. The previous local PSF replay, 16 focused tests, Ruff and Poetry lock validation pass.
- **Related** Q-029 and the [pair tables, source manifest and rerun](output/phase8d-f606w-phase-psf-20261124/README.md).
- **Next** Qualify one long, same-configuration no-injection F606W repeat with deliberate offsets near half a native pixel in both axes. This cohort's median shifts stay below 0.20 px and its directional sample is sparse. The wider-shift flat screen remains deferred.

### 2026-11-24 - Phase 8D - Registered a two-axis F606W intake

- **Changed** Fixed the acceptable centroid fraction at 0.40–0.60 native pixels per axis, with both axes inside the interval for at least half of same-chip matches. Kept the previous stellar, common-pixel and PSF precision rules.
- **Verified** Recorded the protocol checksum before inspecting candidate FITS headers or archive results. Matched the local inventory and public MAST records against STScI's observing listings.
- **Related** Q-029 and the [frozen intake protocol](output/phase8d-f606w-half-pixel-20261124/protocol.md).
- **Next** Finish the native centroid and blind stellar-support checks before any PSF or aperture scoring.

### 2026-11-24 - Phase 8D - Verified a two-axis half-pixel shift and its support limit

- **Changed** Screened 559 FLC roots from the local inventory and MAST. Recorded both centroid fractions and their distributions for 99 putative pairs. GO-11680 Visit 02 supplies the one pair inside the registered two-axis interval.
- **Verified** All six same-chip stars on the 610 s pair fall inside the interval on both axes. Common pixels retain one of two proposed test stars. Same-chip donor checks leave zero qualified test stars, so PSF and full-sample aperture scoring stayed closed. Ordered and visit-only replays agree on the passing pair, and sixteen focused tests, Ruff and the Poetry lock check pass.
- **Related** Q-029 and the [observations, pair table and replay command](output/phase8d-f606w-half-pixel-20261124/README.md).
- **Next** Obtain a configuration-matched long F606W series with a documented two-axis half-pixel shift and enough isolated bright stars to retain at least 15 precision-qualified test stars across three blocks after the frozen checks.

### 2026-11-24 - Phase 8D - Tested the richer-field F606W dither candidates

- **Changed** Registered and evaluated 109 new links across the GO-12517 and GO-13410 coordinated visits and a GO-15594 Omega Centauri parallel pair.
- **Verified** None of the 34 nominal half-pixel links passes the measured two-axis gate. The M5 link gives seven of 206 stars in both intervals with about 0.90° relative rotation. Eight evidence files replay byte for byte. Sixteen focused tests, Ruff and the Poetry lock check pass. PSF and 10 px photometry remain unevaluated on the new links.
- **Related** Q-029 and the [richer-field measurements and replay](output/phase8d-f606w-half-pixel-followup-20261124/README.md).
- **Next** Obtain one same-visit long F606W series with guide-star continuity, a compact documented diagonal half-pixel step and enough isolated stars to pass the reserved precision gate.

### 2026-11-24 - Phase 8D - Checked compact same-visit F606W dithers

- **Changed** Registered the same-visit compact-diagonal intake, checked 1,065 FLC roots from 258 Phase II candidate visits and measured all 18 new matched links.
- **Verified** Two GO-16361 links reach 0.40–0.60 px on both axes with the same guide-star acquisition per pair. Each has one fresh match and zero common-aperture test stars. The blind screen leaves PSF and flux acceptance open. Twenty-seven blind evidence files and both plan inventories replay byte for byte. Sixteen focused tests, Ruff and Poetry lock validation pass.
- **Related** Q-029 and the [observation records, results and replay](output/phase8d-f606w-compact-dither-20261124/README.md).
- **Next** Qualify one deliberately dithered stellar calibration field with an intra-orbit F606W diagonal and enough isolated bright stars for the common-pixel, same-chip donor and reserved precision checks.

### 2026-11-24 - Phase 8D - Preflighted the NGC 1835 F606W field

- **Changed** Extended the compact intake to FLC command offsets for 99 targeted stellar visits and ran the unchanged blind enrollment, common-pixel, donor phase and precision checks on the same-acquisition NGC 1835 shutter-A pair.
- **Verified** The NGC 1835 nominal diagonal uses shutter B. Its two 408 s shutter-A exposures have one and six eligible catalog stars and no reciprocal pair. All seven fresh configuration-matched links lack a planned two-axis half-pixel command. Four evidence files replay byte for byte. Sixteen focused numerical tests, Ruff and Poetry lock validation pass.
- **Related** Q-029 and the [intake, blind results and reproduction](output/phase8d-f606w-stellar-preflight-20261124/README.md).
- **Next** Obtain a dedicated same-acquisition M5 F606W sequence with actual long shutter-A coverage at both diagonal positions.

### 2026-11-24 - Phase 8D - Checked M5 F606W acquisition feasibility

- **Changed** Resolved all 12 public individual FLCs in the targeted archive and provided a single-orbit worksheet with four 350 s exposures at two diagonal positions.
- **Verified** GO-11615 has only 150 s individual exposures. The four GO-12517 visits have one shutter-A exposure each. The mixed-shutter Visit 13 diagnostic has 138/270 same-chip matches within both phase limits. The shutter-A PSF and photometry gates remain open. The worksheet covers both initial blades and its planning estimate fits the generic visibility allowance. Six evidence files replay byte for byte and sixteen focused numerical tests pass.
- **Related** Q-029 and the [archive census, phase distributions, worksheet and replay](output/phase8d-f606w-m5-acquisition-20261124/README.md).
- **Next** Obtain an allocated HST visit for the M5 worksheet and validate the exact orbit and guide-star availability in APT.

### 2026-11-25 - Phase 8D - Ran the local M5 APT planners

- **Changed** Built an unallocated APT test visit for the frozen M5 worksheet and ran Orbit Planner and Visit Planner in APT 2026.5.1.
- **Verified** All four 350 s exposures remain in orbit 1 with one acquisition, one dither and zero overruns. The single-gyro Visit Planner output has three positive visibility windows. A fresh run reproduces the audited summary byte for byte. The real guide-star selection remains open.
- **Related** Q-029 and the [planner reports, local APT model and repeat command](output/phase8d-f606w-m5-apt-20261125/README.md).
- **Next** Obtain an allocated HST program that can execute the M5 visit and confirm guide stars for its scheduled orientation and date.

### 2026-11-25 - Phase 8D - Froze a separate Lagoon 300 s RGB intake

- **Changed** Fixed four disjoint three-light-per-filter groups from the two MOANA Lagoon pointings. The intake uses the archived 300 s dark, native green anchors and the existing spatial holdout rules.
- **Verified** The FITS header inventory supplies six or more eligible lights in each tile/filter group. The protocol checksum was recorded before any new WCS or brightness scoring.
- **Related** Q-029 and the [frozen long-exposure intake protocol](output/phase8d-moana-300s-20261125/protocol.md).
- **Next** Verify the individual catalog solutions, rank the prepared triplets using selection blocks and open the reserved measurements only for the frozen choice.

### 2026-11-25 - Phase 8D - Qualified the Lagoon 300 s source groups

- **Changed** Retained the blind start and end groups through strict catalog validation. The primary rejected one tile-1 red light and the only unused red reserve failed the same gate. The affected red stack now requires both of its two validated lights at every covered pixel.
- **Verified** The primary intake solved 35 of 36 lights. The reserve measured 1.295 px overall catalog P95 against 1.0 px. The two-light minimum was recorded before stack preparation and overlap scoring. Both earlier Lagoon 120 s reports reproduced byte for byte.
- **Related** Q-029 and the [catalog support decision](output/phase8d-moana-300s-20261125/catalog-minimum.md).
- **Next** Rank the geometry-qualified triplets using the existing selection partitions.

### 2026-11-25 - Phase 8D - Froze the Lagoon long-exposure triplet

- **Changed** Prepared four native RGB stacks and fixed `t1-late`, `t2-early` and `t2-late` using the existing selection-only ranking.
- **Verified** All six candidate edges meet selection geometry at 0.159–0.223 px P95. The strongest selected edge has linked spatial span 2.282 times the RGB color floor, with positive rank correlations for all three channel pairs.
- **Related** Q-029 and the [selection-only report](output/phase8d-moana-300s-20261125/selection.json).
- **Next** Compare the frozen triplet on the reserved geometry and photometry samples and reproduce the reports.

### 2026-11-25 - Phase 8D - Verified the independent Lagoon 300 s Standard control

- **Changed** Scored the reserved geometry, matched stars and diffuse blocks on the frozen triplet. Retained the long-exposure network as an independent Standard reference.
- **Verified** The three native edges pass at 0.137–0.250 px P95. Standard passes the stellar guard and lowers final mean RGB P95 by 13.80% versus Off. Every Advanced variant scores above Standard and all masks agree. Four TIFFs and the selection and final reports reproduce byte for byte. Independent calibrated RGB, mask, corner WCS and prior 120 s Lagoon checks pass. Sixteen focused source tests, Ruff, scoped mypy and Poetry lock validation pass.
- **Related** Q-029 and the [full measurement and replay](output/phase8d-moana-300s-20261125/README.md). This is source-side reference work.
- **Next** Screen another real RGB network for coherent spatial differences across several overlaps. The positive Advanced gate stays open.

### 2026-11-29 - R3: central-crop anchors and the anchor consistency check

- **Changed**
  - New [`alignment/anchors.py`](src/astromosaic/alignment/anchors.py): a plate solve becomes an anchor candidate, the frame-to-sky rotation fitted on the panel's central 20° crop against the frame's lens. The correctness check needs ≤ 4 px RMS. The consistency check keeps the largest group that agrees within 0.5° and fits the frame orientation from all its samples. A rival group of the same size leaves the frame unanchored.
  - New [`alignment/anchor_solve.py`](src/astromosaic/alignment/anchor_solve.py): `align` checks saved WCS sidecars, then, with `--astap` and `--astap-catalog`, solves central crops in order of detected stars. It searches blind until the frame has an orientation, then hinted at the predicted crop center, and blind again after three hinted failures in a row. It stops at three agreeing anchors or `--anchor-budget` (120 s). `--no-anchors` skips anchoring.
  - Solution format 2 ([`alignment/solution.py`](src/astromosaic/alignment/solution.py)) adds the frame's sky rotation and its anchor checks (panel, source, accepted, fit, offset, reason). Panel statuses gain *anchored* and *linked*. Format 1 still opens. Anchored frames render on the sky with a sky WCS; unanchored frames keep the leveled relative frame.
- **Checked**
  - Six new tests ([`test_anchors.py`](tests/numerical/test_anchors.py)): crop size; a 2° wrong solve that fits the lens is rejected while three correct ones fix the frame within 0.001°; a solve with a 20% wrong scale fails the fit check; two disagreeing solves leave the frame unanchored; JSON round trip and format 1; predicted crop centers.
  - `panaroma1` with the 10 R0 sidecars attached (scratch copy): all 10 pass and agree (0.006–0.067° from the frame orientation), the frame is anchored and all 23 panels are placed. With panel 6 moved by 3° and panel 7 rolled by 2°, both still fit the lens (1.7 and 3.0 px), and the consistency check rejects them; they stay placed as *linked*.
  - `panaroma1` without sidecars, `align --save --astap …`: 5 min 4 s end to end, anchor solving a few seconds in total (blind crop solves 0.4–2.3 s, hinted 0.2–0.5 s). Panels 1, 15 and 17 are accepted; panel 6 fails the fit check at 5.9 px; several hinted and blind attempts found no solution. The orientation differs from the sidecar result by 0.023°.
  - Anchored linear export (ZEA, 120″/px, 5,400²) in 35 s: ten bright stars across the field (Alpheratz to Deneb) peak within 1 px of their catalog positions.
  - Finding (Q-047): panels 6 and 7 of R0 are not wrong solves; the earlier 590–1,530″ came from whole-field TAN fits.
  - Full suite (`python -m pytest`): 339 passed, 38 skipped. Ruff passes, and mypy reports only the 10 earlier errors.
- **Next** R3: whole-field catalog matching from the anchored poses and catalog terms in the bundle adjustment; derived TAN-SIP sidecars; the export targets and a desktop check of the aligned preview. Hinted ASTAP crop solves often fail where blind ones succeed; check the hint radius and field height.

### 2026-11-30 - R3: alignment sources key includes the file names

- **Changed** [`MosaicProject.alignment_sources_key`](src/astromosaic/storage/project.py) now hashes each panel's file name with its size and timestamp (key version 2). Before, swapping two panels of equal size and timestamp kept a stale alignment. The folder stays out of the key, so moving a project with its images keeps the alignment. Alignments saved with key version 1 read as stale; run `align` again.
- **Checked** New test: two panels with equal size and timestamp, swapped, make the solution stale; it fails with the old key. This also fixes the intermittent failure of `test_stale_alignment_is_ignored_and_not_saved`, whose fixture files could share a size and timestamp. The alignment solution tests passed five runs in a row. Full suite: 340 passed, 38 skipped. Ruff passes, and mypy reports only the 10 earlier errors.
- **Next** As in the previous entry.

### 2026-11-30 - R3: whole-field catalog matching and catalog terms in the bundle adjustment

- **Changed**
  - New [`alignment/catalog_match.py`](src/astromosaic/alignment/catalog_match.py): for each anchored frame, every panel's sky area is covered by catalog cones of at most 10° (skipping cells without sky coverage). The brightest Gaia stars, about 1.5 per detected star, are read from the local ASTAP catalog (the sparsest installed D catalog) and projected through the panel's camera. Detected stars and catalog stars are paired as mutual nearest neighbors at 12 px, then 6 px, then three robust sigmas (2.5–6 px), refitting the panel rotation after each round. A panel's matches count when there are at least 30 and five times the number expected by chance.
  - [`alignment/bundle.py`](src/astromosaic/alignment/bundle.py): `adjust_component` takes starting poses, the frame's sky rotation and catalog matches. It then fits on the sky with every panel free; catalog residuals carry weight 0.3 and have their own outlier rejection. The result reports the new frame-to-sky rotation.
  - `align` runs two passes of matching and adjustment on every anchored frame when `--astap-catalog` is given (`--no-catalog-match` skips it). The report adds `catalog`: matches, residual P50/P95 overall and by distance from the principal point, the orientation change, and each panel's matches against chance.
  - Solution format 3 ([`alignment/solution.py`](src/astromosaic/alignment/solution.py)) saves the frame's catalog matches and residuals and each panel's kept matches and P95. Panels with verified catalog matches become *anchored*. Formats 1 and 2 still open.
- **Checked**
  - Three new tests ([`test_catalog_match.py`](tests/numerical/test_catalog_match.py)), synthetic sky with three linked panels:
    - An anchor 0.08° off and a lens 1% too long are corrected: orientation within 0.005°, focal length within 0.2%, k1 within 0.005, and every panel *anchored*.
    - A pose 1.5° off is rejected by the chance check.
    - Cones stay within 10° and skip a masked lower half.
  - `panaroma1` with the 10 R0 sidecars (`align --save --astap-catalog …`, 5 min 9 s end to end, catalog adjustment 10 s per pass):
    - All 23 panels pass the chance check, with 453–1,970 matches against 2.5–6.2 expected by chance.
    - 36,981 of 37,097 catalog matches are kept. Catalog residual P50/P95 is 0.40/1.35 px; by distance from the principal point, P95 is 1.60, 1.13 and 1.47 px.
    - The overlap residual P95 rises from 0.81 to 0.93 px (P50 0.39 px), and the frame orientation moves by 0.017°.
    - All 23 panels are saved as *anchored*, and the project reopens with the solution.
  - The catalog residual by altitude is not reported, because projects have no capture time or location (Q-049).
  - Full suite (`python -m pytest`): 343 passed, 38 skipped. Ruff passes, and mypy reports only the 10 earlier errors.
- **Next** R3: derived TAN-SIP sidecars for anchored frames, the export targets, a desktop check of the aligned preview, and Test1 with its anchors. Hinted ASTAP crop solves often fail where blind ones succeed.

### 2026-11-30 - R3: derived TAN-SIP WCS from the alignment

- **Changed**
  - New [`alignment/derived_wcs.py`](src/astromosaic/alignment/derived_wcs.py) fits a TAN-SIP to each panel camera of an anchored frame over the whole image. The tangent point is the principal point. Forward (A, B) and inverse (AP, BP) polynomials are fitted by least squares on a 41-column grid and checked in pixels on an offset grid, both directions. The smallest order from 3 to 6 within 0.05 px is kept, otherwise the best one. A fit worse than 0.5 px, or a field reaching beyond 75° from the axis (wide fisheyes), is declined with a reason.
  - New `astromosaic project export-wcs PROJECT -o FOLDER` writes, for each panel with a derived WCS, `NN-<stem>.wcs.json` in the existing sidecar format (stage `camera-model`, bound to the source and sky mask) and `NN-<stem>.wcs`, a data-less FITS header like astrometry.net writes. The sidecars are not attached to the project. `align` ignores attached `camera-model` sidecars as anchors because they are not independent of the alignment. The panel table and solve details label the stage "Alignment camera model".
- **Checked**
  - Four new tests ([`test_derived_wcs.py`](tests/numerical/test_derived_wcs.py)): a rectilinear lens with k1, k2 and a principal point offset, plain and mirrored, is reproduced within 0.06 px through Astropy's own SIP evaluation at random pixels. A wide equisolid fisheye is declined. Only anchored frames get a WCS. The CLI writes both files, the sidecar reloads against its source, and the command refuses an existing folder and a project without an alignment.
  - `panaroma1` (the aligned project from the previous entry): all 23 panels get a 5th-order TAN-SIP, at most 0.047 px from the camera model (P95 0.020 px, inverse at most 0.047 px), in 6 s. In the central third, the derived WCS agree with the three SIP-3 Gaia sidecars within a 0.30–0.43 px median, and with the TAN-only ASTAP sidecars within 0.75–3.0 px, which a TAN without distortion terms cannot reach.
  - Full suite: 347 passed, 38 skipped. Ruff passes, and mypy reports only the 10 earlier errors.
- **Next** R3: the export targets, a desktop check of the aligned preview, and Test1 with its anchors. A desktop action for exporting the derived WCS can follow the desktop check.

### 2026-11-30 - R3: export targets and Test1 merge measured

- **Changed** No code change. Measured full-resolution photo exports of aligned projects against the [Section 2.2](docs/core_base_update.md#22-success-measures) targets, run in-process with the peak working set read from Windows.
- **Checked**
  - Test1 (scratch copy with absolute source paths): `align --save --astap … --astap-catalog …` in 38.6 s. Panel 1 is anchored from a blind central-crop solve (1.2 s, fit 1.46 px). Panel 2 is placed through the star link (439 inliers) and both panels are catalog-matched (1,410 and 1,404 stars). After the catalog terms: overlap P50/P95 0.24/0.60 px, catalog P50/P95 0.89/2.91 px. A parallel blind crop attempt on Panel 2 still ran and failed after 9.6 s; it does not affect the placement.
  - Test1 `project export-photo --grid auto`: 9,329 × 8,040 RGBA 16-bit TIFF in 16.1 s cold (first read of the sources, process start included) and 6.9 s warm; peak working set 0.99 GiB. Target ≤ 20 s and memory budget met. Stars in the overlap are single at 4× zoom. A brightness step remains with the default `--brightness off`; `--brightness standard` takes 31.7 s (offset-only on Panel 2, stellar gain rejected). Seams and brightness belong to R5.
  - Large set: 12 adjacent `panaroma1` panels in two rows (middle row 11–15 and upper row 16–22, 6016 × 4016 linear TIFFs, ZEA). `align --save --astap-catalog …` placed and anchored all 12 in 1 min 57 s, overlap P50/P95 0.35/0.84 px. `export-photo --grid auto --photo-profile linear-srgb`: 14,276 × 12,647 in 27.6 s, peak working set 3.94 GiB (committed 0.62 GiB). Target ≤ 3 min met; budget is 8 GiB. The rendered coverage matches the projected detector rectangles of the 12 cameras at every sampled pixel. All 23 panels at native scale exceed the 2 GiB output limit, as expected.
- **Next** R3: a desktop check of the aligned preview, then the packaged build. The R3 export acceptance item is met for time and memory; seams wait for R5.

### 2026-11-30 - Photo exposure and brightness matching on by default

- **Changed** Owner decision: brightness matching is on by default. New projects, and projects saved before manifest version 10 (which carry no photo settings), now use Exposure metadata and Standard brightness matching ([`photo_settings.py`](src/astromosaic/photometry/photo_settings.py)). Projects that saved explicit photo settings keep them. The two steps do different jobs: exposure metadata applies the gain implied by EXIF exposure time, ISO and aperture, and falls back to off with a reason when metadata is missing; brightness matching then fits an additive sky offset (and a gain only when stars support it) from the overlaps.
- **Checked**
  - Test1: the panels differ in exposure (metadata gain 0.875 on Panel 2). With metadata exposure, Standard fits an offset of 0.048 and lowers the overlap P95 from 0.093 to 0.044; export 7.6 s warm. Without metadata exposure, Standard proposes a 1.29 gain, the stellar check rejects it, and the export takes 28–32 s because the stellar check measures stars on both full panels.
  - 12-panel `panaroma1` set (no EXIF in the linear TIFFs, so exposure falls back to off): 36.2 s, offsets only, overlap P95 0.028–0.038 nearly unchanged. Its remaining steps come from vignetting and gradients, which R5 fits.
  - Full suite: 346 passed, 38 skipped, 1 failed. `test_real_pa4_cropped_preview_matches_all_panels` counts tile mappings to check footprint culling; the overlap fit added mappings to the first, uncached render. The test now pins photo settings to off and passes, with the photo and stellar gain tests (17 passed, 1 skipped). Ruff passes.
- **Next** R3 desktop check. In R5, the stellar gain check needs a faster star measurement when it runs.

### 2026-11-30 - Plan: joint tonal solve for R5

- **Changed** On the owner's request, [Section 7.1](docs/core_base_update.md#71-brightness-color-vignetting-and-gradients) of the reorientation plan now specifies one joint photometric solve over all sky overlaps, in the manner of PTGui, instead of the current chain fit. The chain fit matches each panel to a single neighbor with one luminance gain and offset.
  - **Model.** Shared vignetting per lens group, per-panel and per-channel log-gain and offset, and a relative low-order gradient, all applied in source space.
  - **Samples.** Star-masked samples on the 8× level with a held-out split, plus star flux pairs from the alignment matches; the flux pairs replace the slow per-pair stellar check.
  - **Solve.** A robust sparse least-squares solve.
  - **Degeneracies.** Handled by gauge, priors and an identifiability check.
  - **Components.** Each connected component is solved separately.
  - **Output.** A persisted photo solution with a staleness rule, and seam step diagnostics.
  - **Delivery.** R5 is split into R5a (tonal solve, with its own acceptance: synthetic recovery, seam step ≤ 1% on every seam, stability, outlier overlaps, time) and R5b (seams and multiband blending).
- **Checked** Content and anchors of the edited plan sections. No application change.
- **Next** R3 remaining items: a desktop check of the aligned preview, an unanchored `panaroma1` run on real data, avoiding the blind attempt on Test1 Panel 2, and a packaged build.

### 2026-11-30 - R3: desktop check of the aligned preview

- **Checked** The source desktop (OpenGL preview, second monitor) opened the aligned Test1 copy (manifest version 11) with a small driver script that does not touch the recent-projects list. Results:
  - **Grid.** *Build Preview* renders through the camera-model geometry on the same grid as the CLI export: ICRS TAN, 9,329 × 8,040 px, 25.10″/px.
  - **Detail.** Fit view and 1:1 native samples work. At 1:1 the stars along the seam are single, and the Lagoon region shows no doubling.
  - **Photo settings.** The project keeps its saved photo settings (exposure and brightness off), and the seam step is plainly visible. With *Exposure metadata* and *Standard* chosen in Mosaic Settings, the desktop reports the same fit as the CLI: Panel 2 gain 0.875 and offset +0.0484, held-out P95 from 0.093 to 0.044. The step is smaller but still visible along the lower overlap edge; that remainder is for R5a.
  - **Old project.** The version 4 Test1 manifest opens unchanged (checksum identical after closing). Its preview fails with "Expected an existing celestial WCS … Run Plate Solve", as before.
- **Findings** These are workflow gaps, not rendering defects:
  - The desktop has no Align action; alignment runs only through `astromosaic align`.
  - The panel table shows WCS *Missing* for aligned panels and has no alignment status.
  - The preview error for an unaligned project points to Plate Solve, not to Align.
  - The planned Align view and status badges are R6 work. A minimal Align command in the desktop would close the gap earlier.
  - The window title shows 0.1.0b33 because the venv's installed package metadata is stale (`pyproject.toml` is 0.1.0b36).
- **Next** R3: an unanchored `panaroma1` run on real data, avoiding the blind attempt on Test1 Panel 2, then the packaged build.

### 2026-11-30 - R3: desktop Align, parallel blind anchors and an unanchored real-data run

- **Changed**
  - **Parallel blind anchor solves** ([`alignment/anchor_solve.py`](src/astromosaic/alignment/anchor_solve.py)). While a frame has no orientation, up to three central crops are solved blind side by side, and the first candidate stops the others. A crop that failed or was stopped blind is retried once, hinted, after another crop orients the frame.
  - **Shared alignment flow.** The flow moved into [`pipeline/alignment.py`](src/astromosaic/pipeline/alignment.py) (`AlignOptions`, `align_project`, `AlignResult`); the CLI `align` command uses it with unchanged output.
  - **Desktop Align action.** An *Align* button in the Panels view and *Tools → Align Sky Panels* run `AlignJob` off the UI thread, with stage messages and cancellation. The job uses ASTAP and its catalog from Plate Solve Settings; without them it aligns unanchored. The solution is committed to the project as an undoable edit, and the status line reports how many panels were placed and anchored.
  - **Alignment column.** The panel table's Overview shows each panel's alignment status (*Anchored*, *Linked*, *Unanchored*, *Unplaced*, or *Outdated* when the panels changed).
  - **Preview hint.** The preview error for a panel without a WCS now suggests Align or Plate Solve.
  - **Installed metadata.** The editable install was refreshed (`poetry install --only-root`), so the source desktop title shows 0.1.0b36.
- **Checked**
  - **Test1 alignment** (`align --save` with ASTAP): 25 s, down from 38.6–45 s, within the 30 s warm target. Panel 2's blind crop was stopped after 1.2 s when Panel 1 solved in 1.1 s. Its hinted retry also fails in ASTAP (0.3 s), but Panel 2 is catalog-matched and anchored. The overlap P95 is 0.60 px.
  - **Unanchored `panaroma1`** (`align --save --no-anchors`, real data): all 23 panels placed in one frame, none anchored, 155 s. A 60″/px render (10,482 × 10,504) merges all panels, carries `AMFRAME = 'UNANCHORED'` and has no celestial WCS. Brightness seams remain, as expected without photo matching (R5).
  - **Tests.** Two new anchor tests: the retry after a failed blind crop, and a slow blind search stopped by the first solve. A new desktop test runs the Align action with a stubbed flow, checks the saved solution, the status column and *Outdated*, and checks that one sky panel cannot be aligned. The preview hint test was updated.
  - **Static checks.** Ruff passes; mypy reports only the 13 earlier test-annotation errors.
- **Next** R3: the packaged beta 37 build with the Align action, then R5a.

### 2026-11-30 - Local Windows beta 37 with the desktop Align action

- **Changed** Built 0.1.0b37 from a clean worktree of commit `aaa4392e40f2c3a7a5caf654042feae60f5c2f00` with the locked main/build environment (CPython 3.13.18, desktop and gaia extras). The builds are `dist/AstroMosaic-0.1.0b37-windows-x64/` (launcher SHA-256 `1C188EE2742EE15F56292D17BEA68CE06078312AE62D019B91E4CC173A7DE05E`) and `dist/astromosaic-cli-0.1.0b37-windows-x64/` (launcher SHA-256 `D7572C75D626466A21106902720FC26A43DEFE8A7797043C182B1DAEB1EDEED3`), each with `BUILD-INFO.json`. Earlier builds are kept.
- **Checked**
  - **Source.** Full suite: 350 passed, 38 skipped (after updating the panel table's critical columns). Ruff passes; mypy reports the 13 earlier test-annotation errors.
  - **Packaged CLI.** `--version` prints 0.1.0b37. `align --save` with ASTAP on a Test1 copy takes 30 s: one anchored frame, both panels placed, and Panel 2's blind crop stopped when Panel 1 solved.
  - **Packaged desktop** on the second monitor. The title shows 0.1.0b37. On the version 4 Test1 project, *Align* placed and anchored both panels (status column *Anchored*), using ASTAP from Plate Solve Settings. *Build Preview* then rendered the aligned mosaic on the ICRS TAN 9,329 × 8,040 grid with Exposure metadata and Standard brightness. The app was closed without saving, and the manifest checksum is unchanged.
  - Both launcher checksums match `BUILD-INFO.json`.
- **Next** R3 is complete except the altitude report (Q-049, recorded, not a gate). Next stage: R4a (GPU viewer) by the plan order, or R5a (joint tonal solve) if the owner moves it forward.

### 2026-11-30 - R4a: GPU compositor core on verified node grids

- **Changed**
  - Owner choice: R4a (GPU mosaic viewer) before R5a. Its first slice is the GPU compositing core, verified offscreen before it enters the desktop viewport. [ADR-0039](docs/adr/0039-gpu-mosaic-viewer.md)
  - [`geometry/warp.py`](src/astromosaic/geometry/warp.py): `TileWarp.cells()` returns the exact node values and each cell's state (interpolated, or touched by the panel); `in_panel` uses it unchanged. `from_region(..., always=True)` builds a grid even where exact evaluation would be cheaper.
  - New [`geometry/node_grid.py`](src/astromosaic/geometry/node_grid.py): `PanelNodeGrid` packs one panel's grid for textures. It holds float32 nodes, an int32 cell state (outside, interpolated or a 1-based override slot) and exact per-pixel coordinates for cells that failed the CPU check. `evaluate()` is the reference lookup that mirrors the shader.
  - New [`ui/gpu_mosaic.py`](src/astromosaic/ui/gpu_mosaic.py): `GpuMosaicCompositor` uploads nodes, cell state, the override atlas, the pyramid level (RGB32F or R32F) and an R8 validity texture. It draws each panel into an RGBA32F target with additive `weight × value`, `weight`. The shader interpolates with Catmull-Rom, samples four texels with full support as `sample_visual` does, and applies gain, offset and gradient. A coordinates mode returns source x, y for parity checks. It needs OpenGL 3.3 core, refuses software renderers and textures over the limit, and raises `GpuMosaicUnavailable` for the CPU fallback. `offscreen_compositor()` opens it on a private context.
- **Checked**
  - Node grids reproduce `TileWarp.in_panel` exactly in coverage and within float32 rounding (2e-3 px) on a reduced distorted overview, a shifted 1:1 window, a ZEA domain edge and a strict tolerance where every cell is exact (4 tests).
  - Native tests (`ASTROMOSAIC_TEST_OPENGL=1`, RTX 4070, 6 passed): GPU source coordinates match the CPU warp within 0.05 px with identical mapped pixels on the reduced overview (24×), the 1:1 detail window and the ZEA edge with override cells. A two-panel blend with a masked hole, weights 1 and 2 and a gain/offset/gradient correction matches the CPU visual path for RGB and mono at levels 1 and 2. Coverage differs only in a one-pixel band at each panel edge, and interior values differ by less than 5e-4, the size of OpenCV's 1/32 px rounding.
  - Finding: at 24× reduction on the wide SIP field every touched cell fails the 0.02 source-pixel check, so the atlas holds exact coordinates for most of the raster. A tolerance scaled to the level factor would shrink it, for the CPU preview as well; recorded in ADR-0039 for measurement.
  - Full suite (`python -m pytest`): 354 passed, 39 skipped (the native compositor tests skip without `ASTROMOSAIC_TEST_OPENGL=1`). Ruff passes. mypy reports 10 earlier test-annotation errors and none in the new code; the shared synthetic geometry moved to `tests/numerical/warp_reference.py` so mypy no longer sees `test_warp` under two names. The new tests live in `tests/numerical/`.
- **Next** R4a: the desktop viewport (resolve pass with the existing stretch, pan and zoom), with the pipeline handing the viewer its panels, levels and node grids; then residency within the VRAM budget, progressive display and the acceptance timings on Test1, `t2` and `panaroma1`.

### 2026-11-30 - R4a: GPU mosaic viewer in the desktop viewport

- **Changed**
  - New [`pipeline/gpu_scene.py`](src/astromosaic/pipeline/gpu_scene.py) (`GpuPanel`, `GpuScene`, without Qt). `preview_mosaic(..., gpu_scene=True)` and `preview_project` add a scene to sky photo previews whose panels all have a decode cache pyramid. The scene holds, for each panel, the node grid on the overview raster within the padded footprint, plus the pyramid level that the CPU rule picks for that raster. Scenes above 1 GiB, scientific previews and previews without a pyramid get none. `DisplayFrame` carries the scene.
  - [`ui/preview_gl.py`](src/astromosaic/ui/preview_gl.py): `OpenGLPreview` (now OpenGL 3.3 core) composites a frame's scene into an RGBA32F target at device resolution. A resolve pass applies the CPU tone (linked levels, midtones or preserved tone, sRGB). `view_mapping` turns the image rectangle into a raster origin and step. It records upload and frame times (`measure_frames`), and a compositor failure falls back to the CPU frame texture. The compositor gained `accumulate()` for a bound framebuffer, and `release()` tolerates objects Qt already destroyed.
  - `PreviewJob` asks for a scene while the viewport's GPU setting is on and no scene has failed. The status line reads "OpenGL · GPU mosaic".
  - Fix: `paintGL` disables blending first. Blending left on in the widget context added the background colour to the plain OpenGL display. The new test found this on a large photo frame.
- **Checked**
  - Scene tests: the photo preview scene picks the 2× level for about three output pixels per raster pixel, and stays empty for scientific previews and with the decode cache off.
  - Native tests (`ASTROMOSAIC_TEST_OPENGL=1`, RTX 4070, second monitor): 8 compositor tests and 6 viewport/GPU-setting tests pass. The scene rendered offscreen matches the CPU photo preview tile: coverage differs only along edges, interior P99 < 2e-3. In the desktop viewport, the plain CPU frame display and the GPU scene match `stretch_rgba` within 6 of 255 at more than 100 interior points. Zoom and pan repaints stay under 33 ms at P95. Clearing the frame releases every texture, and a forced compositor failure shows the CPU frame on OpenGL and stops further scenes.
  - Test1 (unanchored scratch alignment, 2 panels, read-only): the overview preview with a scene took 1.35 s warm, with a 1,108 × 945 raster, level 4, no override cells, 38 MiB of textures and a 0.04 s upload. Over 120 repaints, zoom took 0.87/1.11 ms and pan 0.65/1.03 ms at P50/P95. At high zoom the seam shows single stars, but the image is soft because the level-4 texture is magnified until the CPU detail arrives. The overlap brightness step remains (R5a).
  - `panaroma1`: the R0 linear TIFF derivatives are scientific previews and need `--assume-surface-brightness`, so no scene is prepared. The R4a acceptance on `panaroma1` needs the GPU path for scientific previews, or a photo (sRGB) derivative.
  - Full suite: 355 passed, 39 skipped, 1 failed. The failure was a desktop test stub of `preview_project` that did not accept `gpu_scene`; after the fix all 8 tests in that file pass. Ruff passes; mypy reports 10 earlier test-annotation errors and none in the new code.
- **Next** R4a: build the scene before the CPU frame, so the first view shows within the 0.3 s coarse target. Then use finer levels for detail views within the VRAM budget, add the scientific preview path, and measure `t2` and `panaroma1`.

### 2026-11-30 - R4a: GPU view from the first proxy

- **Changed**
  - [`pipeline/mosaic.py`](src/astromosaic/pipeline/mosaic.py): `preview_mosaic(..., gpu_scene=True)` builds the scene before the CPU frames, on the overview raster the viewport asked for (`_scene_raster`). The 160 px proxy, the 512 px baseline and the final frame all carry the scene, so the desktop composites at screen resolution as soon as the first proxy arrives.
  - The scene picks each panel's pyramid level from the median spacing between neighboring mapped nodes. It samples the grid only when no node pair maps. On Test1 this cut scene building from 0.35 s to 0.04 s, because the sparse grid evaluation had taken 0.29 s.
- **Checked**
  - New test: every proxy shares the final frame's scene, and the scene raster follows the requested 1,024 px overview.
  - Test1 (warm, `adaptive_edge` 1536, 3 runs): the first proxy with a scene arrives after 0.24, 0.24 and 0.42 s, against 0.16–0.26 s without one. The preview totals are 1.39–1.88 s, against 1.27–1.73 s. The scene raster is 1,536 × 1,311 at level 4, 38 MiB, with a 0.04 s upload. Zoom takes 0.84/1.29 ms and pan 0.55/0.96 ms at P50/P95.
  - Desktop (source build, second monitor, scratch Test1 copy, not saved): *Build Preview* shows "OpenGL · GPU mosaic". The view draws at screen resolution while the CPU frame has 392 × 334 samples at the 50% resolution scale. In a fresh process the first view comes after about 21 s, because project preparation (the photo fit) takes most of the time. Warm previews in one process do not repeat that cost.
  - Full suite: 357 passed, 39 skipped. Native GPU tests (`ASTROMOSAIC_TEST_OPENGL=1`): 14 passed. Ruff passes, and mypy reports only the 10 earlier test-annotation errors.
- **Next** R4a: finer levels for detail views within the VRAM budget, the GPU path for scientific previews (`panaroma1` linear TIFFs), then the `t2` and `panaroma1` acceptance timings and a packaged build.

### 2026-11-30 - R4a: GPU view for linear (scientific) previews

- **Changed**
  - [`pipeline/mosaic.py`](src/astromosaic/pipeline/mosaic.py): desktop previews of linear panels (FITS, linear TIFF, XISF) now read through the decode cache with pyramids, as photo previews do. The cache settings (`linear-v1`) name the sky mask fingerprint and the mask provenance. The CPU overview therefore samples the matching pyramid level (plan Section 6, item 6), and the preview gets a GPU scene. Exports and the CLI `preview` (no visual intent) still read the original files.
  - Scene grids use 8 px node cells (`SCENE_NODE_SPACING`). On the strongly reduced `panaroma1` overview, 16 px cells failed the 0.02 px check across most of the disk: 10,672 cells fell back to exact per-pixel evaluation and the scene took 2.4 s. With 8 px cells, 4,010 exact cells remain, along panel and domain edges, and the scene takes 0.4 s. The tolerance is unchanged.
- **Checked**
  - New test: a linear FITS preview reads cached levels, gets a scene with the BLANK/NaN pixels masked, and the CLI-style preview and a cache-off preview get none.
  - `panaroma1` (23 linear TIFF panels, unanchored alignment, scratch copy with the surface-brightness assumption on, read-only): the warm preview with a scene took 16 s. The scene has a 1,532 × 1,536 raster at level 8, 111 MiB and a 0.10–0.14 s upload. Pan at fit view takes 1.2/1.4 ms at P50/P95. The first decode cache build for the 23 panels took about 70 s.
  - `test_gpu_preference_switches_preview_and_falls_back` simulated a broken OpenGL viewport through the frame upload only. The M17 scientific preview now carries a scene, so the test also fails the GPU compositor.
  - Two desktop tests timed out once their scientific previews built cache entries. In those tests, a cache build for a 16 × 12 panel took 4.4 s, and each memory-mapped level took 0.1–0.5 s to open. The cause is `QTest.qWait`, which holds the GIL while it waits. Measured with an offscreen app, a worker thread made 139 GIL hand-offs per second during `qWait(10)` loops, against about 1.9 million with `processEvents` and `sleep`. The desktop event loop releases the GIL, so the application is not affected. The wait helpers in the three desktop test files now call `QTest.qWait(1)` and then `sleep`.
  - [`io/decode_cache.py`](src/astromosaic/io/decode_cache.py) passes level paths to NumPy as strings. `numpy.memmap` resolves `Path` objects through `Path.resolve()`, which takes several system calls per file. This makes every cache open cheaper.

### 2026-11-30 - R4a: finer levels, page residency and the VRAM budget

- **Changed**
  - [`pipeline/gpu_scene.py`](src/astromosaic/pipeline/gpu_scene.py): `GpuPanel` carries `source_spacing` and its finer cache levels (`GpuLevel`, memory-mapped, not copied).
  - [`ui/gpu_mosaic.py`](src/astromosaic/ui/gpu_mosaic.py):
    - Per panel and frame, the compositor picks the coarsest finer level that still resolves one framebuffer pixel. It finds the visible part from a 33 × 33 sample lattice and draws the visible 2,048 px pages of that level.
    - Each page has its own scissor rectangle and is drawn only where the page owns the sample's top-left tap. One extra column and row per page make a paged level match one texture exactly.
    - Two loader threads read and mask pages. The GUI thread uploads at most one page once 8 ms of a frame have passed. A panel keeps drawing from its base level until its pages are resident, and the widget asks for further frames while the compositor reports the view incomplete.
    - The texture budget is half the dedicated video memory (NVX or ATI query), at most 4 GiB, or 1 GiB. Pages are evicted least recently used.
    - Panels outside the view are skipped by their grid rectangle, and the lattice is computed only when a finer level is wanted.
- **Checked**
  - Native tests (`ASTROMOSAIC_TEST_OPENGL=1`, RTX 4070):
    - With 64 px pages and one upload per draw, a paged level refines from the base over several draws to a result bit-identical to one texture.
    - A tight budget keeps the base level without requesting more frames, and twenty scene switches leave no pages.
    - The default budget is 4 GiB on the RTX 4070.
    - 11 compositor tests and 6 viewport and settings tests pass.
  - Page cost on a real 6,016 × 4,016 cache level, per 2,048 px RGB page: 42 ms to read and mask, about 5 ms to upload. Moving the reading to the loader threads cut the zoom-sweep P95 on Test1 from 126 ms to 19–30 ms.
  - Test1 (2 panels, base level 4): a 1:1 view completes in 0.21 s with level-1 pages. Pan at 1:1 takes 4.0/5.3 ms at P50/P95. Zooming in loads 12 pages (601 MiB) for the full-resolution panels.
  - `panaroma1` (23 panels, base level 8):
    - A 1:1 view completes in 0.31 s, against the 0.5 s target.
    - Zoom while pages load takes 5.5/31 ms at P50/P95; panning a detail view takes 12/16 ms.
    - At the deepest zoom, 37 pages (1.4 GiB) are resident.
    - The 1:1 view shows sharp native stars.
    - Before the lattice was limited to panels that need a finer level, the fit-view P95 had risen to 34–44 ms.
  - Stability: across 30 native runs of the GPU test files, one run crashed with an access violation during garbage collection in `test_gpu_settings.py`. The same crash occurs in 2 of 15 runs without these changes, so it is recorded as [Q-050](questions_open_topics.md#q-050---native-gpu-settings-test-crashes-during-garbage-collection). One run failed the keyboard focus check in `test_sky_viewport.py`.
  - Full suite: 357 passed, 39 skipped. Native GPU tests (`ASTROMOSAIC_TEST_OPENGL=1`): 17 passed. Ruff passes, and mypy reports only the 10 earlier test-annotation errors.
- **Next** R4a: GPU overlays (outlines, crop) and CPU final tiles once the view settles, finer node grids for deep zoom, the `t2` acceptance run and a packaged beta.

### 2026-12-01 - Local Windows beta 38 with the GPU mosaic viewer

- **Changed** Advanced the version to 0.1.0b38 and built it from a clean worktree of commit `a490a1e74827473b3a8108bc18cc54b9db43582c`. The worktree used the locked main/build environment (CPython 3.13.18 from python-build-standalone, desktop and gaia extras, PyInstaller 6.22.3). The builds are:
  - `dist/AstroMosaic-0.1.0b38-windows-x64/`, launcher SHA-256 `1ED694D00FB782C800D4662C2B851F3DC78AA08508BE68DB3270DAB9BC95C231`
  - `dist/astromosaic-cli-0.1.0b38-windows-x64/`, launcher SHA-256 `194C83D060CC6352DCA74E29529A9EBB3D12636DD574E77EB97A01784B36DF83`

  Each folder has its `BUILD-INFO.json`, and earlier builds are kept. The build script must run in its own PowerShell process: redirecting its stderr in PowerShell 5.1 turns PyInstaller's INFO lines into terminating errors. The only build warning is the expected missing matplotlib for `astropy.visualization.wcsaxes`.
- **Checked**
  - **Source** (commit `6c41e17`, which carries the code): full suite 357 passed, 39 skipped. Native GPU tests: 17 passed. Ruff passes; mypy reports only the 10 earlier test-annotation errors. `poetry check --lock` passes.
  - **Packaged CLI.** `--version` prints 0.1.0b38.
  - **Packaged desktop.** The title shows `AstroMosaic 0.1.0b38 (Beta)`. The app opened the unanchored Test1 scratch copy through the command panel, and `session preview` built the visual preview. The status reads "OpenGL · GPU mosaic", and after *1:1* it reads "GPU mosaic + native samples". The app closed without saving; the manifest's last write time is unchanged.
  - Both launcher checksums match `BUILD-INFO.json`, and both records name the requested commit.
  - Not checked in the package: `panaroma1` and the frame-time measurements. Those were measured with the source build only.
- **Next** R4a: GPU overlays and CPU final tiles, finer node grids for deep zoom, and the `t2` acceptance run. Owner feedback on the beta 38 viewer.

### 2026-12-01 - R4a: detail node grids for close views

- **Changed**
  - [`pipeline/gpu_scene.py`](src/astromosaic/pipeline/gpu_scene.py): scene panels carry their output geometry (`PanelWarp`), so detail node grids can be built later. `detail_request` decides when a close view needs them. That is the case once one overview raster pixel covers two or more framebuffer pixels. The request names a step: a power of two not coarser than one framebuffer pixel, on a window padded by a quarter of the visible size. `build_detail` builds the grids on the CPU renderer's 16 px lattice, so at unit step they are its nodes. It builds them only for panels whose exact overview cells under the window reach the detector.
  - [`ui/gpu_mosaic.py`](src/astromosaic/ui/gpu_mosaic.py): `set_detail` uploads the detail grids. Inside the detail window a panel draws from its detail grid; outside, it draws from its overview grid. Both passes compute the same detail raster position, so every fragment is drawn by exactly one pass.
  - Desktop: when the view settles, `SceneDetailJob` builds the grids in a worker. The viewport applies them while the same scene is displayed, and asks again only when the view leaves the window or needs a finer step. Closing the window waits for the job.
- **Checked**
  - Shader emulation on the overview grids:
    - Interpolated cells stay within 0.03 source px at output-pixel positions, at any zoom.
    - Exact (override) cells hold one source position per raster pixel. On a 24× reduced wide-SIP overview this puts close-view coordinates off by more than 1 px.
  - New native test (`ASTROMOSAIC_TEST_OPENGL=1`, RTX 4070):
    - With detail grids, coordinates at a 1:1 view match the CPU warp within 0.05 px and the coverage is identical.
    - A wider view crossing the window edge draws every pixel once, without gaps.
    - A mutation that drops the overview pass's window test fails the test.
  - Real data: none of `panaroma1`, Test1, the M17 atlas pair, Paranal or `owner01-pa4` has exact overview cells that reach a detector. Their exact cells lie beyond the detector edge, where every sample is discarded. On these projects the overview grids already meet the 0.05 px target at any zoom. Detail requests on `panaroma1` build no grids and finish within 10 ms. In the desktop on `panaroma1`, *1:1* ran one detail job and the window closed cleanly.
  - Source: full suite 359 passed, 39 skipped. Native GPU, settings and viewport tests: 18 passed. Ruff passes; mypy reports only the 10 earlier test-annotation errors.
- **Next** R4a: the `t2` acceptance run, the GPU texture figures in the status readout, and owner feedback on beta 38.

### 2026-12-01 - R4a: GPU memory in the viewport readout

- **Changed**
  - [`ui/gpu_mosaic.py`](src/astromosaic/ui/gpu_mosaic.py): `GpuResources` reports the renderer, the texture budget and the resident textures by kind: base levels, finer pages, overview node grids and detail grids. The compositor's `resources()` returns them.
  - [`ui/preview_gl.py`](src/astromosaic/ui/preview_gl.py), [`ui/sky_viewport.py`](src/astromosaic/ui/sky_viewport.py): after each GPU scene paint the view signals when the figures change. The renderer label then reads, for example, `OpenGL · GPU mosaic · 370 MiB / 4.0 GiB`, and its tooltip lists the renderer and the breakdown. A CPU fallback reason still shows in the tooltip.
- **Checked**
  - Native tests (`ASTROMOSAIC_TEST_OPENGL=1`, RTX 4070): the breakdown adds up to the compositor's texture total, base levels plus grids equal the resident set under a tight budget, detail grids appear and disappear with `set_detail`/`set_panels`, and the desktop label shows the figures and clears with the frame. New source test for the byte formatting and tooltip text. GPU, viewport and settings tests: 19 passed.
  - Desktop on `panaroma1` (23 panels): fit view `112 MiB / 4.0 GiB` (108 MiB base levels, 4 MiB node grids); after *1:1*, `370 MiB / 4.0 GiB` with 258 MiB in 5 finer pages.
- **Next** R4a: the `t2` acceptance run; then a packaged build.

### 2026-12-01 - R4a: `t2` acceptance run and the coarse proxy before the scene

- **Changed** [`pipeline/mosaic.py`](src/astromosaic/pipeline/mosaic.py): a sky preview with a GPU scene now sends the 160 px CPU proxy first. It then builds the scene and sends the same proxy again with the scene attached, followed by the baseline and final frames. On `t2` the scene's node grids take about 0.45 s, mostly SIP inverse evaluations under the WCS lock, which had delayed the first frame to 0.61–0.67 s. Adaptive refreshes have no proxy and still build the scene first.
- **Checked** R4a acceptance on the owner RTX 4070 (warm caches, 1,536 px scene edge, 4 GiB texture budget). `t2` is the 8917 × 10259 pair of 6000 × 4000 sRGB TIFFs; Test1 has two masked panels; `panaroma1` has 23 panels.
  - First frames (three runs, script): `t2` coarse proxy after 0.22–0.28 s, GPU view after 0.66–0.74 s, preview complete in 1.26–1.32 s; before the change the first frame came after 0.61–0.67 s. Test1: 0.17–0.19 s, 0.25–0.27 s and 0.91–1.04 s. In the desktop window on `t2` (warm, second to fourth preview): first frame 0.19–0.23 s, GPU view 0.35–0.39 s, complete 0.56–0.61 s; the first preview of a new process takes 0.76 s.
  - Frame times on `t2`: zoom 0.83/2.96 ms and pan 0.29/0.61 ms at P50/P95 in the fit view, pan 4.09 ms at P95 after zooming in. *1:1* completes in 0.15 s (5 frames, 4 level-1 pages).
  - Coverage against the CPU preview tile: no differences outside an 8-connected one-pixel boundary band on `t2` (1,008 in the band), Test1 with its masks (967) and `panaroma1` (958). With a 4-connected band, Test1 showed 5 diagonal corner pixels of the mask edge.
  - Coordinates read back from the GPU at output pixels against the exact warp, over every footprint: `t2` at most 0.0022 px over 5.9 M samples (every third output pixel), Test1 0.0017 px over 47 M (every 13th), `panaroma1` 0.0087 px over 71 M (every third). No sample exceeds 0.05 px, and no detail grids are needed.
  - Values on two 1024² *1:1* windows per project, where both paths take one sample per output pixel: `t2` P99 0.0006 and maximum 0.014–0.017 (reference P99 0.05–0.07), Test1 P99 0.0015–0.0018 and maximum 0.013–0.014. Linear `panaroma1`: P99 2.1–2.5 against a reference P99 of 5,000–6,800, with the largest differences at star peaks. These match the OpenCV position rounding documented for R1 (0.013 at sharp stars on `t2`). The overview tile is not a like-for-like reference: the CPU overview averages several samples per pixel, while the GPU samples one level once, so stars differ there (P99 0.023 on `t2`).
  - Memory: at most 370 MiB of the 4 GiB budget. Twenty switches between `t2` and `panaroma1`, alternating fit and *1:1* views, left free video memory (`GL_NVX_gpu_memory_info`) and texture totals unchanged between the first and the last switches.
  - Fallbacks: the native tests cover a forced compositor failure and the setting turned off. A software renderer is refused by name when the compositor is created; none was available to exercise.
  - Source: full suite 360 passed, 39 skipped. Native GPU, scene, detail, viewport and settings tests: 24 passed. Ruff passes; mypy reports only the 12 earlier test-annotation errors.
- **Not yet verified** The packaged build. The `t2` window check ran from source.
- **Next** R4a: a packaged beta with the detail grids, the memory readout and the proxy order; owner feedback on the viewer.

### 2026-12-01 - Local Windows beta 39 build (packaged verification deferred)

- **Changed** Advanced the version to 0.1.0b39 and built it from a clean worktree of commit `da73370cdcef92cb25e106183208a0e89edb9d42`, using the same locked main/build environment as beta 38 (CPython 3.13.18, desktop and gaia extras). It carries the detail node grids, the GPU memory readout and the coarse proxy before the GPU scene. The builds are:
  - `dist/AstroMosaic-0.1.0b39-windows-x64/`, launcher SHA-256 `AABC48AE744E2F0F27687DBD7BF902E06A63C95252C0331360570B903880C8C8`
  - `dist/astromosaic-cli-0.1.0b39-windows-x64/`, launcher SHA-256 `3C8EFBACAFD01A77F2154CFECE669463BC91147ACFF29CA507BC546A9D9B88B8`

  Each folder has its `BUILD-INFO.json`, and earlier builds are kept. Build warnings: the expected missing matplotlib for `astropy.visualization.wcsaxes`, plus hidden imports `deprecated` and `scipy.special._cdflib` that PyInstaller did not find.
- **Checked**
  - **Source** (commit `d581aa1`, which carries the code): full suite 360 passed, 39 skipped. Native GPU tests: 24 passed. Ruff passes. `poetry check --lock` passes.
  - **Packaged CLI.** `--version` prints 0.1.0b39.
  - **Packaged desktop.** The window title shows `AstroMosaic 0.1.0b39 (Beta)`, and the app closed cleanly.
  - Both launcher checksums match `BUILD-INFO.json`, and both records name the requested commit.
  - Not checked in the package, at the owner's request: the GPU preview, the memory readout, close-view detail grids and the proxy order. These were verified with the source build only.
- **Next** Packaged verification of the beta 39 viewer workflows, then owner feedback; R4a GPU overlays and CPU final tiles.

### 2026-12-01 - R4a fallback checks and the packaged desktop check for beta 39

- **Changed**
  - Native tests force a texture allocation failure partway through the panel upload and a render failure. Both show the CPU frame on OpenGL, free all GPU textures and do not retry the compositor on later frames. The software-renderer test is now a function, `software_renderer`, with its own test. Together with the existing compositor and context failure tests and the GPU setting test, this covers the R4a fallback criterion on the owner machine; a real software renderer is still untested here.
  - [`packaging/check-windows-desktop.py`](packaging/check-windows-desktop.py) was last updated for beta 31 and no longer ran. It pressed Preview and Export while panel inspection was still running, kept the export review patch only until the click, and expected the 100% preview scale and a cancellable 1536 × 1024 export, which now finishes before it can be cancelled. It now waits for idle jobs, sets the 100% scale, keeps the review patched until rendering starts and cancels a 4096 × 3072 export. With OpenGL it reports and checks the GPU mosaic scene and the memory readout.
  - The renderer label shows memory below 1 MiB in KiB; a small scene read "0 MiB".
- **Checked**
  - **Packaged beta 39** (`dist/AstroMosaic-0.1.0b39-windows-x64/`, commit `da73370`): the desktop check probe was built from the same commit with the updated check script. CPU (offscreen) and OpenGL (native) both passed: project recovery, relink, alignment, composition, three layer previews and exports, cancel and retry, command panel, ZEA, XISF and bands. With OpenGL the sky preview's GPU scene was active on the RTX 4070 with 36,944 texture bytes, and the label read "OpenGL · Native samples · 0 MiB / 4.0 GiB" (the KiB fix comes after this build). The launcher checksum still matches `BUILD-INFO.json`, which now records this verification.
  - The interactive check through screen control was not possible: access to the beta 39 window was denied in this unattended session.
  - **Source** (commit `8a0f0f6`): full suite 360 passed, 39 skipped. Native GPU, settings and viewport tests (`ASTROMOSAIC_TEST_OPENGL=1`): 25 passed. Ruff passes on `src`, `tests` and `packaging`.
- **Not checked** `t2` and `panaroma1` in the packaged desktop, close-view detail grids and frame times in the package, and a real software OpenGL renderer.
- **Next** Owner check of beta 39 on `t2`; a beta 40 with the KiB label when other changes collect; R4a closure once the packaged `t2` view is confirmed.

### 2026-12-02 - R4a closed after the owner check of beta 39

- **Changed** Records only. The owner checked the packaged beta 39 GPU view on `t2` and accepted it. A review of the remaining R4a scope found both open items already delivered: outlines and crop are drawn with QPainter on the OpenGL widget after the resolve pass, and the settled CPU detail frame ("native samples") is the CPU final tile. R4a is closed in the [reorientation plan](docs/core_base_update.md#r4a--gpu-mosaic-viewer) and [ADR-0039](docs/adr/0039-gpu-mosaic-viewer.md); Q-035 notes the closure.
- **Checked** Owner check of the packaged `t2` view (owner report). Documentation links reviewed. No code changed, so no tests were run.
- **Not checked** A real software OpenGL renderer (refused by name and covered by a native test); detail grids and frame times measured in the package.
- **Next** R4b: projections on the camera model and analytic shaders for live center, roll and projection changes. The beta 40 with the KiB memory label follows with R4b changes. Q-049 (altitude report) stays open for R3.

### 2026-12-02 - R4b: stereographic and cylindrical sky grids

- **Changed**
  - [`geometry/__init__.py`](src/astromosaic/geometry/__init__.py): sky grids add STG, CAR, CEA and MER as FITS WCS. Zenithal grids roll the plane as before. Cylindrical grids roll the sphere about the center by the same angle and store the native pole as the reference point (`PV1_1 = 0`, `PV1_2 = 90`, `LONPOLE`). A reference point at the center cannot describe a roll of 90° on the celestial equator; WCSLIB rejects it. Output points beyond the longitude seam or outside a domain have no sky position, and fitted sample shifts cannot fill them.
  - [`geometry/footprint.py`](src/astromosaic/geometry/footprint.py): `wide_footprint` bounds camera-model panels from their detector edges unless a panel holds a singular direction (the STG antipode, the cylindrical native poles); legacy WCS panels keep the full path.
  - Auto Frame keeps the chosen projection, refuses STG fields beyond 160° with a message, and suggests no plane rotation for cylindrical grids. The CLI `--projection`, the Mosaic Settings list and the layer history name the new grids. Manifest version 12 saves them, and older versions reject them.
- **Checked**
  - New tests: each cylindrical grid against an independent rolled-sphere model at 12 orientations, including the equator at ±90° roll and the poles (within 1e-6″, round trip 1e-6 px); every wide grid against TAN near the center; the stereographic half-angle law and bearings; domain edges; FITS header round trips; footprint enclosure and singular directions; a CAR preview and FITS export against the model; auto frame per projection; manifest version 12.
  - Full suite (`python -m pytest`): 420 passed, 39 skipped. Ruff passes; mypy reports only the 12 earlier test-annotation errors.
  - `panaroma1` (scratch project over the R0 linear TIFFs, `align --save --no-anchors`, 23 panels placed): Auto Frame and preview in ZEA, STG, CAR, CEA, MER and rolled CAR and MER in 4.5–7.7 s each, without wrap or domain errors. Exports at 480″/px: STG 10.1 s, CAR 22.1 s. Viewer node grids (8 px cells, 1024 px raster) against the exact warp: at most 0.025 px (MER), with identical coverage.
  - Found: Auto Frame centers cylindrical grids on the mean direction, so on this dome a native pole falls on the horizon (Q-051).
- **Not checked** The desktop GPU scene on the new grids (the script ran without the decode cache, so no scene was built; the node grids were checked directly), the packaged build, and photo exports.
- **Next** R4b: cylindrical framing of all-around fields (Q-051); Panini/Vedutismo with an output geometry in NumPy; analytic shaders for live center, roll and projection changes.

### 2026-12-02 - R4b: cylindrical grids frame on the pan axis (Q-051)

- **Changed** [`pipeline/framing.py`](src/astromosaic/pipeline/framing.py): the owner chose the horizon as the default cylindrical axis. Auto Frame for CAR, CEA and MER now estimates the axis the panels were panned about: on a level head every panel's detector rows (or columns in portrait) are perpendicular to it, and on an equatorial mount it is the celestial pole. The grid puts its native pole on that axis, so the horizon runs along the equator, and puts the longitude seam where the coverage, weighted by the circle of latitude, is thinnest. The fitted grid carries the matching roll, and its width never exceeds 360°. When the axis is undetermined (panels not spread around it) or the center is locked, the earlier mean-direction framing applies.
- **Checked** New test: two rows of landscape or portrait cameras on a tilted pan head with an empty sector; the fitted pole is within 0.01° of the axis and the center within 3° of the middle of the coverage. `panaroma1` frames in CAR and MER as a horizontal 360° band with the trees along the bottom, without a manual center or roll. Full suite: 423 passed, 39 skipped.
- **Not checked** The desktop view of the new framing and the packaged build.
- **Next** R4b: Panini/Vedutismo with an output geometry in NumPy; analytic shaders for live center, roll and projection changes.

### 2026-12-02 - R4b: Panini and vedutismo sky grids

- **Changed**
  - [`geometry/panini.py`](src/astromosaic/geometry/panini.py): the general Panini plane (Sharpless, Postle and German 2010) with its closed-form inverse and longitude limit, in NumPy. Its eye distance (0 rectilinear, 1 classic Panini, up to 4) is the variable-distance family that panorama tools call vedutismo; `RenderSpec.panini_distance`, `--panini-distance` and a Mosaic Settings field set it, and Panini manifests save it.
  - [`geometry/__init__.py`](src/astromosaic/geometry/__init__.py): `PANINI` sky grids. FITS has no Panini projection, so the output geometry keeps the CAR WCS of the same center and roll and maps its plane to and from that native frame (`sky_output_geometry`, `PanelGeometry.panini`). Render, preview, photo preparation and Auto Frame build the output from `RenderSpec.output_geometry()`.
  - Auto Frame frames Panini on the pan axis like the cylindrical grids and keeps it within 150° of longitude and 75° of latitude. Camera-model panels take the full path in Panini, because the plane diverges toward the seam. Exports drop the celestial WCS and record `AMPROJ = 'PANINI'`; previews carry no output WCS. The CLI, Mosaic Settings and manifest version 12 name the grid.
- **Checked** New tests: plane round trips at five distances, the definition and the rectilinear limit, domain edges, the output geometry against an independent model (1e-6″) with a 1e-6 px round trip at distances 0.4, 1 and 2.5, the distance through save and reopen, agreement with CAR near the center, and a two-panel preview and FITS export against the model without a WCS. `panaroma1` renders in Panini on the pan axis in 6.3 s. With the decode cache, the GPU viewer scene builds all 23 panels on the Panini and the axis-framed CAR grids, and the node grids stay within 0.028 px (Panini) and 0.023 px (CAR) of the exact warp with identical coverage. Full suite: 436 passed, 39 skipped; Ruff and mypy (`src`) pass.
- **Not checked** The desktop window on Panini grids (the scene was built from a script), and the packaged build.
- **Next** R4b: analytic shaders for live center, roll and projection changes; interactive crop.

### 2026-12-02 - R4b: analytic camera-model warp in float32, GLSL and the compositor

- **Changed**
  - [`geometry/analytic_warp.py`](src/astromosaic/geometry/analytic_warp.py): the viewer's analytic chain as a float32 NumPy model. Output pixel → plane position relative to the grid center → direction in a view frame local to the center (one inverse per projection, including Panini) → camera ray through one 3×3 matrix per panel → lens projection and radial distortion → source pixel. The view frame is read from the float64 output geometry, so dragging the center or roll will change only that frame.
  - [`ui/analytic_glsl.py`](src/astromosaic/ui/analytic_glsl.py): the same chain in GLSL, line for line; [`ui/analytic_shader.py`](src/astromosaic/ui/analytic_shader.py) renders its source coordinates into an RGBA32F target for the parity check.
  - [`ui/gpu_mosaic.py`](src/astromosaic/ui/gpu_mosaic.py): `set_analytic_view(frame, raster_scale)` makes the compositor draw camera-model panels through the analytic chain, from their base level over the whole viewport, with their fitted sample shift; `set_analytic_view(None)` returns to the node grids. The viewport does not call it yet.
- **Checked**
  - New tests: the float32 model against the float64 renderer for all seven grids with a distorted rectilinear and an equisolid lens and three panel poses (under 0.05 px, identical coverage away from the detector edge); the GLSL renderer against the float64 renderer with `ASTROMOSAIC_TEST_OPENGL=1` on the RTX 4070: at most 0.0010 px, and within 0.0010 px of the float32 model; the compositor's analytic draw against its node-grid draw (under 0.05 px) and, after a 12° roll with no new grids, against the float64 renderer of the rolled grid (under 0.05 px, identical coverage) in STG, CAR and Panini.
  - `panaroma1` (23 aligned panels, Auto Frame per grid): the float32 model is within 0.0024 px of the exact warp in ZEA, STG, CAR, CEA and MER and 0.0070 px in Panini; the GLSL renderer is within 0.0087 px in every grid. Coverage agrees in both. Full suite with `ASTROMOSAIC_TEST_OPENGL=1`: 451 passed, 66 skipped, 3 failed. The three failures (`test_sky_viewport` OpenGL cases and `test_close_real_preview_releases_opengl`) fall back to the CPU preview because the earlier CPU cases of the same run start the Qt application on the offscreen platform; they fail the same way with this change stashed. Run alone (`-k opengl`) on the native platform, all three pass with the new shader. Without the variable they are skipped as before. They now skip with that reason in a combined run instead of failing.
  - Drag timing on `panaroma1` (offscreen on the RTX 4070, all 23 panels in a 1600 × 900 view of the whole grid, center and roll changed every frame, view frame computed per frame): P95 8.2 ms in CAR, 17.3 ms in STG and 18.1 ms in Panini, within the 33 ms target.
- **Not checked** Mouse dragging in the desktop viewport, which does not drive the analytic view yet, and the packaged build.
- **Next** R4b: connect viewport drags of the center and roll (and projection switching) to `set_analytic_view`, rebuild node grids when the drag ends, and check the frame time in the desktop; interactive crop; then a packaged beta for the owner.

### 2026-12-02 - R4b: viewer drags of the sky center and roll

- **Changed**
  - [`pipeline/sky_drag.py`](src/astromosaic/pipeline/sky_drag.py): a drag keeps the grid's size, scale, projection and crop and turns the sky. Moving keeps the grabbed sky point under the pointer with a pitch about the view's x axis and a yaw about its y axis, so a drag along a row of a cylindrical grid turns the sky about its pole and keeps the horizon level. Rolling turns the sky about the grid center by the angle the pointer sweeps. `ViewFrame.pose` turns the dragged view frame back into the grid's center and roll.
  - [`ui/sky_viewport.py`](src/astromosaic/ui/sky_viewport.py) and [`ui/preview_gl.py`](src/astromosaic/ui/preview_gl.py): Shift+drag moves and Shift+right-drag rolls the sky grid when the GPU scene is shown and every panel has a camera model; Esc cancels. The GPU view draws the drag through the analytic warp and keeps it until the rebuilt preview arrives. Outlines and the detail window are hidden during a drag.
  - [`ui/project_window.py`](src/astromosaic/ui/project_window.py): releasing saves the grid as one undoable step ("Move Sky Grid"), locks the center, turns automatic framing off and rebuilds the preview. A running preview is cancelled and the drag is applied when it stops.
  - Unanchored projects frame themselves at every preview; they now keep a locked center and its roll, which refer to the saved alignment's frame, and previews report the grid they used. Auto Frame with a locked center frames STG fields beyond 160° by leaving out the far part instead of failing.
- **Checked**
  - New tests: pose round trips for five grids; a move keeps the grabbed point under the pointer (under 0.001″) and its view frame equals the frame of the saved grid; a row drag on CAR keeps the native pole; a roll turns the sky with the pointer; drags need a sky position; an unanchored preview keeps a locked center and roll.
  - Desktop (scripted on the second monitor, `panaroma1` copy, RTX 4070, window about 0.9 of the screen): Shift+drag and Shift+right-drag in CAR, Panini and STG. Drag frame times P95 12.4–14.3 ms for moves and 6.3–7.4 ms for rolls (target 33 ms). Each release was saved and the rebuilt preview (2–8 s) shows the same view as the drag. A row drag in CAR keeps the horizon level. Full suite with `ASTROMOSAIC_TEST_OPENGL=1`: 465 passed, 69 skipped; Ruff and mypy (`src`) pass.
- **Not checked** A hand drag by the owner and the packaged build.
- **Found** The preview and TIFF exports are a vertical mirror of the photos (Q-052). In Panini a row of the plane is not a circle of latitude, so exact point tracking adds pitch to a horizontal drag.
- **Next** Owner decision on Q-052; a packaged beta 40 with the R4b changes; interactive crop on the dragged grid.

### 2026-12-02 - Q-052: sky grids north-up like the photos

- **Changed**
  - The owner confirmed that previews and exports must match the photos. [`geometry.sky_output_wcs`](src/astromosaic/geometry/__init__.py) now stores rows top-down (`CDELT2 < 0`, zenithal roll matrix `F R F`), so row 0 is the north or native-north edge. A grid is the former grid with its rows reversed: same sky, same center and roll. The viewer, crop, outlines, overlays, TIFF and XISF need no flip and now show the sky as the camera saw it.
  - [`io/fits_export.py`](src/astromosaic/io/fits_export.py): FITS exports write the rows bottom-up (`RasterMosaicWriter(bottom_up_height=...)`) with `flip_rows_header`, so FITS files are unchanged on disk (positive `CDELT2`, the former PC terms).
  - Manifest version 13 marks crops in the new row order; crops in earlier manifests are mirrored on load and keep their sky.
  - Auto Frame's plane-rotation search and the SIP check's standard coordinates follow the new row direction ([`framing.py`](src/astromosaic/pipeline/framing.py), [`distortion.py`](src/astromosaic/astrometry/distortion.py)).
  - [`tools/prepare_application_test_fixtures.py`](tools/prepare_application_test_fixtures.py) gives fixture panels the application's grid as display WCS; the local `data/application-tests` cases were regenerated (old copies in `data/application-tests-pre-q052`).
- **Checked**
  - New [`test_grid_orientation.py`](tests/numerical/test_grid_orientation.py): row 0 is north and east is left in all seven grids, a positive roll still turns x toward north, the flipped FITS header describes the reversed rows, the bottom-up writer, a FITS export with positive `CDELT2`, and the crop migration from version 12. Tests that compare FITS rows with previews, or picked crops in pixel rows, were updated to the new order. Full suite with `ASTROMOSAIC_TEST_OPENGL=1`: 487 passed, 69 skipped (one band-manifest downgrade check fixed after the run and rerun alone); Ruff and mypy (`src`) pass.
  - `panaroma1` (RGB): Auto Frame CAR preview and TIFF export show the trees below the sky; the STG view shows the sky from inside with the trees around the rim. Panini still leaves empty grid below the horizon because wide edge samples stretch the vertical extent (framing, not orientation).
- **Not checked** The packaged build and a hand check by the owner. Saved composition placements (sky layer over foreground) from earlier manifests are not migrated; their sky crop rows refer to the former row order.
- **Next** Packaged beta 40 with the R4b changes and this fix; interactive crop on a dragged grid; R5a.

### 2026-12-02 - Local Windows beta 40 build

- **Changed** Advanced the version to 0.1.0b40 and built it from a clean worktree of commit `f34946403b88981c93c134e750aa456952d6bd51`, using the locked main/build environment (CPython 3.13, desktop and gaia extras). It carries the R4b stereographic, cylindrical and Panini grids, the analytic camera-model warp, the viewer drags of the sky center and roll, and the Q-052 north-up grids. The builds are:
  - `dist/AstroMosaic-0.1.0b40-windows-x64/`, launcher SHA-256 `724C8044300EADF7817BDC8FDE71F8A1886B5B35B272F8C1A916E7457B65E015`
  - `dist/astromosaic-cli-0.1.0b40-windows-x64/`, launcher SHA-256 `02D7AACC69FFF8807646E9981422D4B6F0F8986C7D427F9BA0DB0A5AEE0078C9`

  Each folder has its `BUILD-INFO.json`, and earlier builds are kept. Build warnings are the known ones: missing matplotlib for `astropy.visualization.wcsaxes`, and hidden imports `deprecated` and `scipy.special._cdflib`.
  - [`packaging/check-windows-desktop.py`](packaging/check-windows-desktop.py) compared FITS exports with the preview in stored row order and failed after Q-052. It now reads FITS tiles in sky-grid row order (commit `ea9bd6e`).
- **Checked**
  - **Source** (commit `f349464`): full suite 486 passed, 40 skipped (`python -m pytest`). `poetry check --lock` passes; ruff passes on `packaging`.
  - **Packaged CLI.** `--version` prints 0.1.0b40. `project export` of the `panaroma1` CAR project to TIFF took 49 s and shows the trees below the sky.
  - **Packaged desktop.** The window title shows `AstroMosaic 0.1.0b40 (Beta)`, and the app closed cleanly. The desktop check probe built from `ea9bd6e` passed with CPU (offscreen) and OpenGL (native): project recovery, three layer previews and exports, cancel and retry, command panel, ZEA, XISF and bands. With OpenGL the GPU scene was active on the RTX 4070 with 36,944 texture bytes, and the readout showed 37 KiB / 4.0 GiB.
  - Both launcher checksums match `BUILD-INFO.json`, and both records name the requested commit.
- **Not checked** An owner hand check of the dragged grid, the crop and the orientation in the packaged desktop; `panaroma1` in the packaged desktop window.
- **Next** Owner check of beta 40; interactive crop on a dragged grid; R5a.

### 2026-12-03 - Owner check of beta 40 and the start of R5a

- **Changed** The `panaroma1` project used for the R4b checks lived in a session scratch folder. It is now kept at `data/panaroma1/panaroma1.astromosaic` (not versioned), with its source paths rewritten to `output/r0-baseline-panaroma1/linear/` and the common surface-brightness scale declared.
- **Checked** The owner opened `panaroma1` in the packaged beta 40 desktop: the preview works and the orientation matches the photos (Q-052 accepted). Hard straight brightness steps remain between the frames.
- **Found** The linear preview of `panaroma1` applies no brightness correction: the R3 chain fit runs only for photo panels (an ICC profile or an sRGB EXIF tag), and these linear TIFFs have neither. R5a must apply to linear and photo panels alike. The preview error for undeclared units is not clear to a photographer.
- **Next** R5a, the joint tonal solve; the owner chose it before the interactive crop.

### 2026-12-03 - R5a: the joint tonal solver

- **Changed** [`photometry/tonal.py`](src/astromosaic/photometry/tonal.py): the Section 7.1 model `I' = g·I/V(r) + o + G(u, v)` solved in one robust problem (`least_squares`, soft-L1, sparse Jacobian, log-gains) over paired overlap samples and star flux ratios. Per connected component, the panel with the most overlaps is the reference. Panels without overlap keep their exposure prior. Vignetting is shared per lens group and needs radial leverage (the spread of r² differences between the two sides); terms whose posterior corner uncertainty is too large return to their prior and are reported. Noise and star scatter are estimated from the residuals, and corrupted overlaps are down-weighted one at a time. Held-out samples give each seam's step before and after. The module has no I/O; the pipeline is not connected yet.
- **Checked** New [`test_tonal_solve.py`](tests/numerical/test_tonal_solve.py) on synthetic 3 × 3 sets (gains ±30%, per-channel white balance, 40% corner vignetting, relative planes, a curved sky, 80 star pairs per overlap, 1% star scatter): gains within 0.5%, the vignetting curve within 1% at every radius, gradients within 0.2% of the sky level as a mean over the detector, every held-out seam step ≤ 1%. Extrapolated to the corners alone, the gradient error reaches 0.25%: where the sky is nearly planar across a panel, a small gain error trades against the plane, and the star pairs decide the gain. Also: thin overlaps leave vignetting at its prior; removing one panel changes no gain by more than 1%; a cloud on one overlap is the only overlap down-weighted; separate components get their own reference; disabled terms stay at zero. Ruff and mypy pass on the new module.
- **Not checked** Real data; the solve time on 23 panels (the 3-channel synthetic solve takes about 2.5 s).
- **Next** R5a: overlap samples from the mosaic panels (8× level, star mask, spatial roles), star flux pairs from the alignment, and the correction applied in the CPU renderer, the GPU viewer and export for linear and photo panels.

### 2026-12-03 - R5a: tonal correction in the preview and export

- **Changed**
  - [`pipeline/tonal_fit.py`](src/astromosaic/pipeline/tonal_fit.py): overlap samples in panel space. A 64 px grid on each panel is carried through the sky into every panel whose sky cap overlaps it, and both sides are read as 5 × 5 block medians on the 8× decode-cache level, only where the whole block is valid. Spatial roles come from 4 × 4 point blocks; at most 300 samples are kept per pair. The solution is cached by panel identity and geometry, not by the output grid.
  - [`photometry`](src/astromosaic/photometry/__init__.py): `TonalTerms` on `PanelCorrection`, applied in source space by the CPU renderer and, with the same formula, by the GPU compositor's shader.
  - [`pipeline/mosaic.py`](src/astromosaic/pipeline/mosaic.py), [`storage/project.py`](src/astromosaic/storage/project.py): aligned (camera-model) projects with *Standard* brightness fit and apply the terms in previews and exports; exports still sample the original files and take only the samples from the cache. Exports record the solve in HISTORY.
  - Solver changes from the real data: a damped Gauss-Newton with soft-L1 reweighting replaces `least_squares` (synthetic tests 26 s to 4 s); a gain is fitted only for panels with star flux pairs, otherwise it keeps its exposure prior, because on `panaroma1` the free gains collapsed toward zero against offsets and planes; the vignetting curve is held within 0.3–1.05 on the detector; the radial leverage threshold is 0.3; corrupted overlaps are down-weighted in at most three rounds.
- **Checked**
  - `panaroma1` (23 panels, no star pairs yet): the solve takes 8.2 s and the preview 11.6 s with it. The preview before and after (`output/r5a/panaroma1-before-after.png`, not versioned): the frame edges in the sky are gone; faint edges remain along the rim among the trees. The fitted corner vignetting is 46%. Held-out seam steps fall from P50/P95 7.8%/27.3% to 3.2%/15.1%; the samples include trees and the horizon (no sky masks), and the remaining residual still correlates with the radius difference and the horizontal position.
  - New tests: the panel terms reproduce the solved correction exactly; the GPU blend matches the CPU visual path with tonal terms (RTX 4070, `ASTROMOSAIC_TEST_OPENGL=1`). Full suite: 493 passed, 40 skipped; mypy (`src`) and Ruff pass.
- **Not checked** The desktop window and the packaged build; photo (ICC) panels, which keep the chain fit; the 1% seam target.
- **Next** R5a: star flux pairs from the alignment detections (free gains), then sky-only samples (altitude or masks) and the residual vignetting shape; persistence, toggles, CLI and the report.

### 2026-12-04 - R5a: star flux pairs fix the panel gains

- **Changed**
  - [`pipeline/tonal_stars.py`](src/astromosaic/pipeline/tonal_stars.py) (new): around each overlap sample, the brightest star of the first panel (SNR ≥ 30) is carried through the sky into the second panel, found again within 3 px and measured in both with the same aperture (r = 7 px, annulus 10–14 px) on the full-resolution cache level. Only green is measured: stars of about 2 px fall on different Bayer photosites in the two panels, and on `panaroma1` the red and blue ratios scatter by about 35% against 18% for green.
  - [`photometry/tonal.py`](src/astromosaic/photometry/tonal.py): the solve now has two stages. The gains come from the star pairs alone, in a robust linear fit with log vignetting as a nuisance polynomial; a measured reference keeps its gain, otherwise the component's mean fitted gain stays at the prior. The sky solve then fits offsets, gradients and vignetting with the gains held. In the joint solve the sky term pulled the gains: with one reference fixed, every other gain shrank together (to 0.001–0.04) to shrink the sky differences, and with a mean-gain constraint they still spread over 0.2–2.5 because the samples hold trees and changing glow. New option `achromatic_gain`: one gain change per panel for all channels; the pipeline uses it.
  - [`pipeline/tonal_fit.py`](src/astromosaic/pipeline/tonal_fit.py), [`pipeline/mosaic.py`](src/astromosaic/pipeline/mosaic.py): the fit measures the star pairs (stage `tonal-stars`) on the full cache level; sample points that do not map into a panel no longer produce a cast warning.
- **Checked**
  - `panaroma1`: 1,424 green star pairs; the gains lie within 0.87–1.13 and agree with a fit that holds the sky vignetting instead; the tonal step takes 15.6 s (preview 17.5 s). Held-out seam steps: 7.8%/27.3% (P50/P95) before, 3.7%/19.7% with star gains, 3.2%/15.1% with the exposure prior alone. At a hard stretch both corrected previews are nearly seamless; with star gains a few faint panel edges show on the right. The sky metric includes trees and the horizon, so it does not decide between them; the star gains are measured photometry and stay.
  - Both previews report every panel gradient as unconstrained (sky residual noise about 11% of the sky level); this predates the star pairs.
  - New tests: star pairs on two synthetic panels recover gain × vignetting ratios (median error < 0.5%) and reject saturated stars; achromatic star gains hold within 0.5% when a fifth of one panel's sky samples carry +20% foreground. Full suite: 497 passed, 40 skipped; mypy (`src`) and Ruff pass.
- **Not checked** The desktop window and the packaged build; photo (ICC) panels.
- **Next** R5a: sky-only samples (altitude or masks), which should bring the sky noise down so that the gradients become constrained; then the residual vignetting shape, persistence, toggles, CLI and the report.

### 2026-12-04 - R5a: sky-only overlap samples

- **Changed**
  - [`pipeline/tonal_sky.py`](src/astromosaic/pipeline/tonal_sky.py) (new): estimates the open sky of a panel on its 8× cache level when no sky mask is saved. Foreground is structure that survives a 3 × 3 median (stars vanish at this level; foliage, branches and horizon edges stay), windows of about 250 source pixels without a star, and dark pixels along their edge. The noise is measured on the calm, starry part, because dark ground is calm but quieter than sky. The foreground is dilated, and sky islands that are small or enclosed by foreground are dropped.
  - [`pipeline/tonal_fit.py`](src/astromosaic/pipeline/tonal_fit.py): overlap samples are taken only where the 5 × 5 block lies wholly in the sky; the masks are computed on four threads (23 `panaroma1` levels in 1.6 s). Star pairs follow the samples, so they come from the sky as well. [`pipeline/mosaic.py`](src/astromosaic/pipeline/mosaic.py) skips the estimate for panels with a saved sky mask.
- **Checked**
  - `panaroma1`: the masks take the lit and dark trees and the ground and keep the vignetted corners of the sky panels. Held-out seam steps fall to P50/P95/max 3.4%/10.0%/28% (from 3.7%/19.7%/46% with tree samples). The gains lie within 0.91–1.11; the preview takes 16 s, the tonal step 14 s. Before and after: `output/r5a/panaroma1-sky-only.png` (not versioned). At a hard stretch the sky shows no panel edges; faint edges remain at the rim.
  - Gradients: allowing a corner uncertainty of 2% instead of 0.5% keeps the panel gradients and lowers P95 to 5.0%, but they also apply to the tree-filled corners and turn the foreground near the rim blue (median foreground blue 200 → 540). The strict limit stays until the additive terms follow the sky mask ([Q-053](questions_open_topics.md#q-053---tonal-sky-terms-on-the-foreground)). The sky residual scatter is about 7–9% of the sky level; about 3% per sample side is noise of the 5 × 5 block medians, and the rest changes between exposures.
  - New tests: the sky estimate removes dark ground and lit foliage and keeps a starry sky, a sky-only panel and invalid pixels; sampling skips the estimated foreground. Full suite: 501 passed, 40 skipped; mypy (`src`) and Ruff pass.
- **Not checked** The desktop window and the packaged build; saved sky masks together with the tonal solve.
- **Next** Q-053: weight the additive tonal terms by the sky mask in both renderers, then allow the gradients again; or persistence, toggles, CLI and the report.

### 2026-12-04 - R5a: sky terms follow the sky

- **Changed**
  - [`pipeline/tonal_sky.py`](src/astromosaic/pipeline/tonal_sky.py): `sky_estimate` returns the sample mask (dilated by 4 reduced pixels) and a render weight that follows the foreground edge (dilated by 1, Gaussian feather σ 1.5 reduced pixels, 0–255).
  - [`photometry`](src/astromosaic/photometry/__init__.py): `SkyWeight` (a reduced uint8 grid with its factor, bilinear between grid centers) on `TonalTerms.sky`; the CPU renderer multiplies offsets and gradients by it, so the foreground keeps only the gain and vignetting correction.
  - [`ui/gpu_mosaic.py`](src/astromosaic/ui/gpu_mosaic.py): each panel with a weight holds it as an R8 texture; the shader interpolates it with `texelFetch` exactly as the CPU does.
  - [`pipeline/tonal_fit.py`](src/astromosaic/pipeline/tonal_fit.py): the sky estimates are made once per solve and cached with it; the gradient limit is 2% again with a gradient prior of 2% of the sky level; far-off mapped points no longer overflow the block index cast.
- **Checked**
  - `panaroma1`: held-out seam steps P50/P95/max 2.0%/5.0%/19.7% (strict gradients: 3.4%/10.0%/28%). Median foreground color (1022, 133, 257) against (1036, 141, 249) with strict gradients and (1060, 21, 540) with the gradients but no weight. Comparison: `output/r5a/panaroma1-q053.png` (strict, weighted, unweighted; not versioned). A few blue patches remain in dark trees on the left rim, where the estimate takes foliage for sky. The preview takes about 45 s cold.
  - New tests: the weight is off deep in the foreground and on over the sample mask, `SkyWeight` interpolates between grid centers, the terms leave the foreground's additive part out, and the GPU blend matches the CPU path with a sky weight. Full suite with `ASTROMOSAIC_TEST_OPENGL=1`: 505 passed, 77 skipped; Ruff and mypy (`src`) pass.
- **Not checked** The desktop window and the packaged build. Panels with a saved sky mask need no weight: their foreground is invalid in the sky source.
- **Next** R5a: persistence of the solution, toggles and CLI flags, the report.

### 2026-12-04 - R5a: faster star pairs and solve

- **Changed**
  - [`pipeline/tonal_stars.py`](src/astromosaic/pipeline/tonal_stars.py): the overlap pairs are measured on four threads, and the search windows use plain medians (they are wholly valid) instead of `nanmedian`. Geometry calls hold a lock, because a WCS-backed geometry is not safe to share between threads.
  - [`photometry/tonal.py`](src/astromosaic/photometry/tonal.py): the damped Gauss-Newton step uses a Cholesky solve; on this machine `np.linalg.solve` spent 10–20 ms on a 220 × 220 system in OpenBLAS threading against 0.3 ms.
- **Checked**
  - `panaroma1`: star pairs 19.4 → 2.5 s, the solve 12.6 → 8.0 s in the preview (2.4 s alone; the rest is contention with the tile threads that run at the same time), the tonal step 33 → 14 s and the preview 37 → 18 s. Seam steps and gains are unchanged.
  - Full suite: 504 passed, 40 skipped; Ruff and mypy (`src`) pass.
- **Next** R5a: persistence of the solution, toggles and CLI flags, the report.

### 2026-12-04 - R5a: term toggles and the seam step report

- **Changed**
  - [`photometry/photo_settings.py`](src/astromosaic/photometry/photo_settings.py), [`storage/project.py`](src/astromosaic/storage/project.py): `PhotoSettings` has `vignetting` and `gradient` (both on by default); they choose the tonal solve's terms. Turning one off saves manifest version 14 with both values in the photo record; default projects keep their earlier version.
  - [`ui/project_settings.py`](src/astromosaic/ui/project_settings.py): Mosaic Settings → Photo has *Vignetting* and *Sky gradient* check boxes, enabled with *Standard* brightness.
  - [`cli/project.py`](src/astromosaic/cli/project.py): `project set-photo` and `export-photo` take `--[no-]vignetting` and `--[no-]gradient`. Exports print the seam step report (P50, P95, the three largest held-out steps) and put a `tonal` block in the JSON: seams, gains, references, corner vignetting per lens group, star pairs, samples, time and notes ([`pipeline/tonal_fit.py`](src/astromosaic/pipeline/tonal_fit.py) `TonalReport`, carried on `MosaicResult` and `PreviewFrame`).
- **Checked**
  - `astromosaic project export data/panaroma1/panaroma1.astromosaic`: 82 seams, 1,579 star pairs, 6.2 s solve; seam steps P50 2.0%, P95 5.0%, max 19.7% (seam 9 / 23, from 72.9%). Corner vignetting 52%.
  - New tests: manifest version 14 round trip and the CLI flags; the settings dialog toggles; the report holds plain JSON values. Full suite: 505 passed, 40 skipped; Ruff and mypy (`src`) pass.
- **Not checked** The desktop window and the packaged build; `export-photo` of `panaroma1` needs a photo profile and photo panels still skip the tonal solve.
- **Next** R5a: the persisted solution and its staleness rule; photo (ICC) panels.

### 2026-12-04 - R5a: photo panels join the tonal solve

- **Changed**
  - [`pipeline/mosaic.py`](src/astromosaic/pipeline/mosaic.py), [`pipeline/photo_preparation.py`](src/astromosaic/pipeline/photo_preparation.py): on aligned projects with *Standard* brightness, photo (profile-managed) panels now go through the joint tonal solve as linear panels do. The photo fit keeps color and exposure and skips its brightness chain; each panel's exposure gain becomes its tonal gain prior, and the tonal gain replaces it in the correction.
- **Checked**
  - `astromosaic project export-photo data/panaroma1/panaroma1.astromosaic --photo-profile assume-srgb --tone preview`: 83 seams, 2,450 star pairs, 6.7 s solve; seam steps P50 2.3%, P95 5.9%, max 13.8%. The exported sky shows no panel edges (`output/r5a/photo-check-small.png`, not versioned). With a warm decode cache the export takes 33 s against 19 s with `--brightness off` (1.7×, above the 1.25× R5a target at this 2,625 × 2,630 output size); the first run took 4 min because it built the photo decode cache.
  - Full suite: 505 passed, 40 skipped; Ruff and mypy (`src`) pass.
- **Not checked** A focused test of the photo path with an aligned project; the desktop and the packaged build; the export time ratio at full resolution.
- **Next** R5a: the persisted solution and its staleness rule; export time against the 1.25× target.

### 2026-12-04 - R5a: stored tonal solutions

- **Changed**
  - [`pipeline/tonal_fit.py`](src/astromosaic/pipeline/tonal_fit.py): `fit_tonal(..., store=)` keeps each solution as plain arrays (`.npz`, no pickles) in `tonal/` beside the decode cache, named by a SHA-256 of the solver version, settings, panel cache keys (source, decode settings and saved masks), geometry (alignment), lens groups and gain priors. A later process reads it instead of sampling and solving again; only the sky weights are estimated again (about 2 s). A changed panel, mask or alignment gives another key, so a stale solution is never used; unreadable files count as missing, and the files are rebuildable cache, trimmed with the decode cache.
  - Decision: the solution is kept as cache, not in the project manifest. It is derived from the panels and settings the manifest already records, it is rebuilt when missing, and keeping it out of the manifest keeps saves small and avoids a manifest version for derived data. This meets the R5a persistence criterion (survives save and reopen, stale on panel, mask or alignment changes) without the desktop having to carry the solution into the project.
- **Checked**
  - `panaroma1` preview in two processes: 14.4 s with the solve, 5.1 s with the stored solution (tonal step 11.0 → 2.5 s), the same seam steps. Photo export: 30 s with the solve, 22 s with the stored solution against 19 s without brightness matching (1.16×, within the 1.25× target).
  - New test: a stored solution replaces the solve in a fresh process, matches the solved arrays, is missed when a panel key changes, and a broken file counts as missing. Full suite: 506 passed, 40 skipped; Ruff and mypy (`src`) pass.
- **Not checked** The desktop and the packaged build.
- **Next** R5a: the remaining acceptance items on real data (the 1% seam target, Test1 and the 12-panel set); then R5b seams and blending.

### 2026-12-04 - R5a: tonal summary in the desktop

- **Changed**
  - [`ui/preview_state.py`](src/astromosaic/ui/preview_state.py), [`ui/mosaic_job.py`](src/astromosaic/ui/mosaic_job.py), [`ui/project_window.py`](src/astromosaic/ui/project_window.py): previews carry the `TonalReport`; the command panel summary shows the solve line, the seam step percentiles and the largest step after a preview, and the full report (three largest steps and the notes) after an export, beside the photo lines.
  - [`pipeline/tonal_fit.py`](src/astromosaic/pipeline/tonal_fit.py): `TonalReport.lines(worst=, notes=)` chooses how many steps and whether the notes are listed.
- **Checked**
  - `panaroma1` preview: the report lines are "Tonal solve: 82 seams, 1,579 star pairs, 17,729 sky samples, 6.0 s.", "Seam steps after the solve: P50 2.0%, P95 5.0%, max 19.7% of the sky." and "Seam 9 / 23: 72.9% to 19.7%". Full suite: 506 passed, 40 skipped; Ruff and mypy (`src`) pass.
- **Not checked** The lines in the running desktop window and the packaged build.
- **Next** R5a: the remaining acceptance items on real data (the 1% seam target, Test1 and the 12-panel set); then R5b seams and blending.

### 2026-12-04 - R5a: Test1 seam step

- **Checked**
  - Test1 (scratch copy of `tests/test1.astromosaic`, `align --save`: both panels placed, overlap P50/P95 0.19/0.52 px, removed afterwards): the tonal solve uses 242 sky samples on the one seam and takes 0.15 s (preview 3.1 s). The held-out seam step falls from 39.5% to 0.21% of the sky, within the 1% R5a target. The second panel's gain is 1.525 and the fitted corner vignetting is 61%. The gain follows the stars: 240 green star pairs at similar radii (median 0.59 and 0.56 of the half-diagonal) are 1.50 times brighter in the first panel, although its exposure is shorter (210 s against 240 s, f/2.8, ISO 3200). The difference is in the files (transparency, dew or processing); the exposure prior alone would have scaled the second panel the wrong way.
- **Next** R5a: the 12-panel set and the `panaroma1` seams (P95 5.0%) against the 1% target; then R5b seams and blending.

### 2026-12-04 - R5a: the largest panaroma1 seam steps rest on a few samples

- **Checked**
  - The largest `panaroma1` seam step (panels 9 / 23, 19.7%) lies in a thin strip along the top edge of panel 9 and the far corner of panel 23 (radius 0.89–0.98 of the half-diagonal): 36 samples, 4 held out, 5 star pairs. The next two (10 / 20 at 8.1%, 4 / 13 at 6.1%) have 3 held-out samples each.
  - Held-out residuals per sample, by the larger radius of the two sides: median 4.4–4.9% (P95 12.8–14.3%) up to radius 0.9 and 7.2% (P95 22%) beyond it. The residual is flat over most of the frame, which points to block-median noise and sky change between exposures rather than the vignetting model; the far corners keep a little more.
  - Over the 79 seams with at least 10 held-out samples the steps are P50 1.9%, P95 4.5%, max 5.3%.
- **Changed** [`pipeline/tonal_fit.py`](src/astromosaic/pipeline/tonal_fit.py): `TonalSeam.held_out`; the report marks listed seams with fewer than 10 held-out samples, e.g. "Seam 9 / 23: 72.9% to 19.7% (4 held-out samples)". New test for the mark. Full suite: 507 passed, 40 skipped.
- **Next** The 1% seam target is not met on `panaroma1` (P95 4.5% on supported seams); per-sample residuals of about 4.5% suggest more samples per seam or a smaller block-median noise before a model change. Then R5b seams and blending.

### 2026-12-04 - R5b: feather blending for nightscape panels

- **Changed**
  - [`pipeline/feather.py`](src/astromosaic/pipeline/feather.py) (new): a panel's blend weight rises as a smoothstep from its frame edge over a feather width (default 15% of the shorter frame side), with a floor of 0.001 so the edge stays covered where no other panel reaches.
  - [`pipeline/mosaic.py`](src/astromosaic/pipeline/mosaic.py): camera-aligned (nightscape) projects set the feather on every panel; the tile blend multiplies the panel weight by it. Scientific WCS mosaics and foreground panels keep the linear weighted blend.
  - [`ui/gpu_mosaic.py`](src/astromosaic/ui/gpu_mosaic.py), [`pipeline/gpu_scene.py`](src/astromosaic/pipeline/gpu_scene.py): the GPU viewer evaluates the same weight from a `feather` uniform.
- **Checked**
  - `panaroma1` preview before and after (`output/r5b-feather.png`, not versioned): the straight frame-edge lines along the rim are mostly gone; the inner sky is unchanged.
  - New tests: the feather values and their monotonic rise; the GPU blend matches the CPU path with a feather (24 cases on the RTX 4070). Full suite with `ASTROMOSAIC_TEST_OPENGL=1`: 510 passed, 89 skipped; Ruff and mypy (`src`) pass.
- **Not checked** The desktop window and the packaged build; a feather setting in the UI, manifest and CLI (the width is fixed for now); feathering along sky-mask edges, which follows the frame rectangle only.
- **Next** R5b: the Feather/Linear mode setting with an adjustable width, then the tiled multiband blend.

### Local beta 41 build

- Built 0.1.0b41 from a clean worktree at `28f31ed13fe005ed60120ce9cde05352dfe79ab0` (R5a tonal solve, R5b feather). Desktop launcher SHA-256 `3B6D6D67…C2B0`, CLI `199CB00C…F02E`; recorded in BUILD-INFO.json.
- Source: full suite 505 passed, 40 skipped (77 skipped with OpenGL tests on). Packaged: CLI `--version` 0.1.0b41; panaroma1 export 24 s with the tonal report; desktop check passed on CPU and OpenGL (RTX 4070); title `AstroMosaic 0.1.0b41 (Beta)`.
- Not checked: owner hand test of the feather and tonal results in the desktop. Next: R5b feather mode/width settings, then multiband blending.

### 2026-12-04 - pano16 becomes the main development set

- **Changed** The owner's five Sony A7R (ILCE-7R) ARW panels moved from `tests/pano16/` to `data/pano16/` (ignored, like the other sets) and are now the main development set; `panaroma1` stays as the reserve. The RAW preparation tool accepts ARW as well as NEF, and the camera catalog has the first A7R (4.88 µm, from 35.9 mm and 7360 px), which the align step needs for the focal length in pixels. The regression manifest records `pano16` (5 files); the regression set and plan name it the main set.
- **Checked** Developed to linear TIFFs (7362 × 4920, 24 mm, 8 s, ISO 2500) in `output/r0-baseline-pano16/`. `project create` then `align --save` on `data/pano16/pano16.astromosaic`: all 5 panels star-linked in one component and placed in 30 s, 7 links, kept-pair P95 0.46–0.85 px, unanchored (no catalog run). `project export`: 2681 × 1463 in 25 s, 7 seams, 266 star pairs, seam steps P50 1.8%, P95 2.8%, max 3.0% (worst before: 19.8%). `export-photo --photo-profile assume-srgb --tone preview`: 25 s, P50 2.5%, P95 3.3%; the preview (`output/pano16/photo-small.png`, not versioned) shows a continuous Milky Way without panel edges, a magenta cast from the daylight development and soft terrain at the lower left. Exposure gains stay at 1 because the TIFF derivatives carry no camera make (all panels have the same exposure). New tests for ARW listing and the A7R pixel size; the manifest check passes. Full suite: 514 passed, 40 skipped; mypy at the 22-error baseline.
- **Next** Use `pano16` for R5b (feather settings, multiband blending) and the terrain checks; run `panaroma1` before stage gates.

### 2026-12-04 - Plan: R4c perspective and composition controls

- **Changed** Added stage R4c to the [reorientation plan](docs/core_base_update.md#r4c--perspective-and-composition-controls) at the owner's request: PTGui-style straightening and framing of the whole panorama after the projection choice. A plain left drag moves yaw and pitch and a right drag rolls (Shift no longer needed; view panning moves to the middle button and Space + drag); typed yaw, pitch and roll with Auto Frame as zero; rulers with pixel and degree ticks, draggable guides and an angular grid; Straighten from segments marked as vertical or horizontal; vertical and horizontal perspective shift stored as a reference-pixel offset so FITS WCS stays valid. Sections 5.5, 9 and 12 refer to it.
- **Checked** Plan text and anchors reviewed; documentation only.
- **Next** Continue R5b; start R4c with the direct drag and rulers when the owner chooses.

### 2026-12-04 - R4c: plain drags move and roll the panorama

- **Changed** [`ui/sky_viewport.py`](src/astromosaic/ui/sky_viewport.py): in the sky preview of an aligned project, a plain left drag moves the panorama (yaw and pitch) and a right drag rolls it, as in PTGui; Shift is no longer needed. Shift during a move holds it to the larger of its horizontal and vertical travel (`SkyDrag.update(..., lock=True)` in [`pipeline/sky_drag.py`](src/astromosaic/pipeline/sky_drag.py)). The middle button and Space + left drag pan the view; projects without a camera-model view and the crop tool keep the left-drag pan. A click without movement still selects a panel outline, a double click fits the view, and the status row shows the center and roll during a drag.
- **Checked** New viewport test drives plain, Shift-locked and right drags, a click, a middle-button pan and a Space pan. Full suite 515 passed, 40 skipped; GPU mosaic tests with OpenGL 35 passed; mypy at the 22-error baseline. Not checked: drags in the desktop on `pano16` by hand.
- **Next** R4c item 2: typed yaw, pitch and roll with Auto Frame as zero; then rulers and guides.

### 2026-12-04 - R4c: typed yaw, pitch and roll from the level pose

- **Changed** New [`level_pose`](src/astromosaic/pipeline/framing.py) gives the panorama's level pose: facing the middle of the panels on the horizon of their pan axis, horizon level; without a determined pan axis, the mean direction with north up. Every render of an aligned project computes it (9 × 9 footprint samples per panel) and previews pass it to the desktop. [`pipeline/sky_pose.py`](src/astromosaic/pipeline/sky_pose.py) converts between the grid's center and roll and yaw (right positive), pitch (up positive) and roll (the grid rotation's sign) from that pose. Mosaic Settings shows Yaw, Pitch and Roll spin boxes (0.01°) kept in step with RA, Dec and Rotation, plus a *Level* button; values apply when the dialog is accepted. Zero is the level pose rather than the Auto Frame pose, because Auto Frame centers on the mean direction, which lies above the horizon for wide rows.
- **Checked** New `test_sky_pose.py` (21 tests: round trips in TAN, STG, CAR and Panini, sign conventions, level pose on a synthetic pan head in landscape and portrait, the no-axis fallback) and a dialog test in English and German locales. Full suite 538 passed, 40 skipped; mypy at the 22-error baseline. On `pano16` the Auto Frame ZEA grid reads yaw 0.0°, pitch 40.8°, roll −2.4°; a CAR export at yaw 0, pitch 15 shows a level horizon and an upright tree (`output/r4c/pano16-level.png`, not versioned). `panaroma1` reads pitch 89.2° because its wide azimuth range puts the mean near the zenith. Not checked: the dialog in the desktop by hand.
- **Next** CLI options for yaw, pitch and roll; then R4c item 3, rulers and guides.

### 2026-12-04 - R4c: rulers, guides, grid and horizon in the preview

- **Changed** New [`pipeline/rulers.py`](src/astromosaic/pipeline/rulers.py) (Qt-free): round pixel and degree steps, degree ticks from the angle profile along the central row and column (right and up positive), the grid center, the level pose's horizon line, and `Guide`. New [`ui/preview_rulers.py`](src/astromosaic/ui/preview_rulers.py): rulers on the top and left of the preview with pixel labels below and degree labels above; dragging out of a ruler places a guide. [`ui/sky_viewport.py`](src/astromosaic/ui/sky_viewport.py) draws guides, the degree grid with a center cross and the horizon; a guide is moved by dragging it and removed by dropping it outside the preview. *Rulers*, *Grid* and *Horizon* toggles sit under the preview. Guides are saved in the project at full-grid positions (manifest version 15, only when guides exist) as one undo step each (*Edit Guides*).
- **Checked** New `test_rulers.py` (10 tests: steps, ticks within one output pixel of their angle in TAN, ZEA, CAR and Panini with a crop, the crop-relative center, a straight horizon at pitch 0 and its drop at pitch 10, guide validation), a viewport test (ruler drag places a guide at the expected full-grid row, moving and removing, overlays and hiding the rulers) and a manifest 15 round trip with version checks. Rendered the viewport on `pano16` on the second monitor (`output/r4c/rulers-native.png`, not versioned): labels are readable and the 0° ticks meet at the center cross. Full suite 550 passed, 40 skipped; GPU mosaic tests with OpenGL 35 passed; mypy at the 22-error baseline. The viewport event filter now ignores events once its page layout is destroyed, which removed a teardown error the new ruler layout exposed. Not checked: the rulers in the packaged desktop by hand.
- **Next** R4c item 4: Straighten from marked vertical and horizontal lines; CLI options for yaw, pitch and roll are still open.

### 2026-12-04 - pano16-denoise becomes the master test set

- **Changed** The owner's PixInsight-denoised `pano16` (five 7362 × 4920 RGB 16-bit TIFFs in `data/pano16_denoise/`, not versioned) is the master test set; `pano16` stays as its raw source and `panaroma1` as the reserve. The regression manifest records the set (`pano16-denoise`, 5 files) and the regression set, plan and current state name it. The project `data/pano16_denoise/pano16_denoise.astromosaic` assigns the `linear-srgb` photo profile.
- **Checked** The TIFFs carry an sRGB ICC tag but linear values: median ratio 0.92 and correlation 0.93 against the RawPy development. `align --save`: all 5 panels placed in 44 s with 5 links (P95 ≤ 0.75 px; the 1–2 and 4–5 links of the raw set were not found). `export-photo --tone preview`: 35 s, seam steps P50 0.9%, P95 1.5% with the embedded sRGB and P50 1.3%, P95 1.6% with `linear-srgb` (raw `pano16`: P95 3.3%); the sky is visibly cleaner (`output/pano16_denoise/photo-linear-small.png`, not versioned). The linear `project export` refuses the files because of the sRGB tag ([Q-054](questions_open_topics.md#q-054---linear-pixinsight-tiffs-tagged-srgb)). Manifest check and its test pass.
- **Next** Owner: confirm the PixInsight export is linear (Q-054). Use `pano16-denoise` for the R4c and R5b checks.

### 2026-12-04 - Local beta 42 build

- Built 0.1.0b42 from a clean worktree at `3152936a7835e1ecda4ce721777638fc2e28c7d4` (R4c items 1–3 on top of beta 41). Desktop launcher SHA-256 `9AC8D241…0F78`, CLI `C713802F…BBB`; recorded in BUILD-INFO.json.
- Source: full suite 550 passed, 40 skipped at the R4c merge. Packaged: CLI `--version` 0.1.0b42; `pano16-denoise` photo export in 17 s with seam steps P50 1.3%, P95 1.6%, as from source; desktop check passed on CPU and OpenGL (RTX 4070, GPU scene active); title `AstroMosaic 0.1.0b42 (Beta)`; BUILD-INFO commit and launcher checksum match.
- Not checked: the R4c drags, typed angles, rulers and guides by hand in the packaged desktop. Next: owner review on `pano16-denoise`, then R4c item 4 (Straighten).

### 2026-12-04 - Ground ghosting measured on pano16-denoise

- **Changed** Records only: Q-055 and a note in Section 8 of the reorientation plan. The owner asked why the mountain ridge of `pano16-denoise` is doubled.
- **Checked** Scratch scripts (not in the repository) matched SIFT features between 1/4-scale panels and measured them under the saved star rotations. Ground matches differ by a median 15.4, 32.4, 22.8 and 15.2 px for pairs 1-2, 2-3, 3-4 and 4-5. The capture times are 04:56:15, 04:57:52, 04:59:25, 05:00:42 and 05:01:54, which is 0.79°, 0.39°, 0.32° and 0.62° of sidereal rotation from panel 3. Free ground rotations fitted on 54 inlier matches are 0.71°, 0.41°, 0.37° and 0.59° (residual P50/P95 2.6/3.4 px). A model with one pole axis and the sidereal angles leaves a clean ridge in a feathered render, while the free fit leaves part of the 1-2 doubling.
- **Next** Plan and build the foreground layer on the sidereal model: capture times, pole direction from an anchor or ground matches, and a feathered sky mask choosing the sky or the ground rotation in the CPU renderer and the GPU shader.

### 2026-12-05 - SG S1 - Built: modes, panel roles and automatic sky masks

- **Changed:** Branch `sg1-roles-masks` (7 tasks of the [S1 plan](docs/superpowers/plans/2026-12-05-sky-ground-s1-roles-and-masks.md)). Projects have a *Simple* or *Sky + Ground* mode and each panel a derived role (*Sky*, *Sky + Ground*, *Ground*) with a mask state (*Auto*, *Review*, *Edited*, *Missing*), saved as manifest version 16 only when used. [`pipeline/sky_ground_mask.py`](src/astromosaic/pipeline/sky_ground_mask.py) combines the horizon and structure estimates into one mask; cells where they disagree stay unclassified, and disagreement above 5% or open columns above 10% flag *Review*. New CLI commands `project set-mode`, `set-role` and `auto-masks`. The desktop detects the mode for a new project, offers it in a banner for an existing one, colors the Role column and the preview outlines, shows a 96 × 64 mask thumbnail per panel (double-click opens the editor), and the editor gains *Grow Sky* and *Grow Ground*. Applying the editor marks a mask *Edited*.
- **Verified:** Full suite (`python -m pytest`) 585 passed, 40 skipped; Ruff clean; mypy at the 22-error baseline. `auto-masks` on copies of the real sets with the saved manual *Sky* tags cleared: `pano16-denoise` and `pano16` give *Sky + Ground* for all five panels, with panels 3 and 4 *Auto* and 1, 2 and 5 *Review*; `panaroma1` gives 9 *Sky + Ground* panels (2 *Auto*, 7 *Review*) and 14 *Sky*. The *Review* flags come from real defects (the tree on panel 1, columns without a found horizon on 2 and 5), so the thresholds stay. `panaroma1` panels 1, 8 and 12 have lit or corner foreground but are estimated *Sky* (Q-056). Simple-mode exports of all three sets with beta 42 and the branch have identical pixels and identical bytes apart from the version in the HISTORY card (the source environment reports `0.1.0b37` metadata). Previews in the scratchpad were sent to the owner.
- **Related:** [Q-055](questions_open_topics.md#q-055---ground-ghosting-from-the-sidereal-drift-between-panels), [Q-056](questions_open_topics.md#q-056---automatic-sky-masks-miss-lit-foreground-and-leave-open-columns-unclassified), [design](docs/superpowers/specs/2026-12-04-sky-ground-workflow-design.md).
- **Review fixes:** A final whole-branch review found no critical issues. Three fixes followed, each with a test: a panel set back to *Sky* drops its automatic mask (an edited one stays); the Role menu and `set-role N=auto` offer *Automatic*, and switching to *Sky + Ground* or running `auto-masks` names the panels set to *Sky* by hand (every panel of a `project create` project) instead of doing nothing silently; a reopened project reads its mask thumbnails in the background. Full suite 589 passed, 40 skipped; Ruff clean; mypy at the baseline.
- **Next:** Owner: review the mask previews; then merge `sg1-roles-masks` into `main` and plan S2 (ground stitch).

### 2026-12-05 - SG S1 - Changed: two-label automatic masks

- **Changed:** At the owner's request an automatic mask now has two labels: the sky is found and the rest is ground, with no *unclassified* cells ([`sky_ground_mask.py`](src/astromosaic/pipeline/sky_ground_mask.py)). Structure and dark cells joined to the bottom edge or lower sides are ground, with a one-cell margin; the starry region that reaches the top is sky; structure below 7% of the sky level (the Milky Way) stays sky. The darkness test runs on unsmoothed cells, so thin branches stay joined to their tree. The horizon detector is only a cross-check: more than 10% disagreement on its confident cells flags *Review*. Previews tint the sky blue and everything else green; *Sky* panels are all blue and *Ground* panels all green. The desktop editor proposes the same estimate.
- **Verified:** Full suite (`python -m pytest`) 598 passed, 40 skipped; Ruff clean; mypy at the 22-error baseline. Real sets with the manual *Sky* tags cleared: `pano16-denoise` and `pano16` give *Sky + Ground* and *Auto* for all five panels, with the Milky Way sky and the tree on panel 1 ground down to its thin branches; `panaroma1` gives 14 *Sky + Ground* panels (lit trees on 1 and 8, corner trees on 12 and 16 included) and 9 *Sky*, all *Auto* apart from panel 2, where large lit pines are partly labeled sky and flagged *Review*. Preview sheets were sent to the owner.
- **Related:** [Q-056](questions_open_topics.md#q-056---automatic-sky-masks-miss-lit-foreground-and-leave-open-columns-unclassified) (closed), [design Section 6](docs/superpowers/specs/2026-12-04-sky-ground-workflow-design.md#6-masks).
- **Next:** Owner: approve the merge of `sg1-roles-masks` into `main`; then plan S2 (ground stitch).

### 2026-12-05 - SG S1 - Researched: sky segmentation methods and a U²-Net trial

- **Changed:** [Sky segmentation research](docs/sky-segmentation-research.md): Photoshop's closed Sensei model, the night-landscape stackers, open-source sky models with their licenses, and a scratch-only trial of the MIT U²-Net sky model on all 33 panels of the three sets. No application code changed.
- **Verified:** The model file matches its published SHA-256. U²-Net agrees with our masks on 93–99.7% of cells on frames with a visible horizon and fixes `panaroma1` panel 2, but labels brightly lit crowns sky and calls the starry sky of star-only frames ground (0–80% agreement). 0.16 s per frame on the CPU.
- **Related:** [Q-056](questions_open_topics.md#q-056---automatic-sky-masks-miss-lit-foreground-and-leave-open-columns-unclassified), [Q-005](questions_open_topics.md#q-005---application-licensing-and-distribution-model).
- **Next:** Keep our estimator. Reconsider U²-Net as an optional second opinion for *Review* panels when S3 edge refinement is planned. Owner: approve the merge of `sg1-roles-masks`.

### 2026-12-05 - SG S2 - Built: ground stitch

- **Changed:**
  - Branch `sg2-ground-stitch`, built from the [S2 plan](docs/superpowers/plans/2026-12-05-sky-ground-s2-ground-stitch.md).
  - Ground solution: [`alignment/ground_solution.py`](src/astromosaic/alignment/ground_solution.py) holds the ground groups, panel rotations and held-out link statistics. It is saved as manifest version 17, written only with a current ground solution. `ground_sources_key` covers the sources, roles and masks.
  - Ground features: [`pipeline/ground_stitch_features.py`](src/astromosaic/pipeline/ground_stitch_features.py) detects SIFT features with CLAHE on the ground label, kept a margin away from the sky.
  - Pair links: [`alignment/ground_links.py`](src/astromosaic/alignment/ground_links.py) runs a ratio test, a rotation RANSAC and spread gates.
  - Ground adjustment: [`alignment/ground_solve.py`](src/astromosaic/alignment/ground_solve.py) runs the bundle adjustment with the sky lens held, with 20% of each link's inliers held out.
  - Pipeline entry: [`pipeline/ground_align.py`](src/astromosaic/pipeline/ground_align.py).
  - The `align` command runs the ground stage in *Sky + Ground* projects (`--no-ground` skips it). The panel table gains a *Ground* column. Storing a new sky alignment without a ground result clears the old ground solution.
  - The real-data run tuned the gates, which had been set before any real data. One commit per module, with the evidence in the commit messages:
    - Features per spread cell: 12 → 32.
    - Inlier radius: 3 → 10 px.
    - Ratio test: 0.8 → 0.85.
    - Minimum spread: 0.15 → 0.05.
    - Accepted links before and after tuning: `pano16-denoise` 0 → 4 of 7 candidate pairs, `pano16` 0 → 2 of 7, `panaroma1` 4 → 15 of 31.
    - A scratch ablation over all 16 gate combinations at both caps ran the matching only. On `pano16-denoise` all four adjacent links need the cap, radius and spread changes together: dropping any one of them leaves at most 2 links. The ratio change is not needed there; it raises pair 1-2 from 12 to 15 inliers and adds link 3-4 on `pano16`.
    - The gates were tuned on `pano16-denoise`, the acceptance set itself, so its numbers below are not an independent measurement.
  - New real-data test: [`test_real_ground_align.py`](tests/integration/test_real_ground_align.py).
- **Verified:**
  - Runs used copies of the projects with the manual *Sky* tags cleared, then `auto-masks` and `align --save`, unanchored. Residuals are at full resolution.
  - `pano16-denoise`:
    - 4 links (1-2, 2-3, 3-4, 4-5), one group of all 5 panels, 0 unplaced.
    - Held-out P50/P95 per link: 7.2/7.9, 4.4/7.5, 10.0/14.9 and 3.6/8.0 px. Pooled P95 11.6 px.
    - Ground 12.5 s of a 45 s align.
    - Each ground link's rotation differs from the sky rotation by 0.25–0.41°, which matches the sidereal drift between the captures.
  - `pano16` (raw):
    - 2 links (3-4, 4-5); panels 1 and 2 are unplaced (*no accepted ground link*).
    - Held-out P50/P95 10.1/15.8 and 4.7/6.5 px. Pooled P95 13.6 px.
    - Ground 10.3 s.
  - `panaroma1`:
    - 15 links in two groups: panels 1–3 and 7–11, and panels 4, 5, 12 and 13.
    - Ground panels 6 and 16 are unplaced; 9 panels are *Sky*.
    - Held-out P95 per link 4.8–11.3 px. Pooled P95 9.3 px.
    - Ground 24.8 s of a 182 s align.
    - Every accepted link differs from the sky rotation by 0.1–2.1°, which matches the sidereal rotation over the NEF capture intervals. For example, panels 1 and 9 are 467 s apart, which is 1.95°, and the link measures 1.94–2.08°. Rejected cross pairs disagree by 56–110°.
    - `panaroma1` is a second check, not an independent control, because the gates were also observed on it while tuning: the accepted links agree with the sidereal rotation, and the false cross pairs are rejected. This check was a manual scratch run, not a repository test.
  - The 1.5 px target is missed on every set; it is a reported target, not a gate.
    - Likely cause, not yet proven: feature precision in the 768 px matching view, where one view pixel is about 9.6 px on `pano16-denoise`. Under a loose rotation the candidate matches scatter by up to about 20 px, and the gate keeps those within 10 px. The 1/4-scale Q-055 fit (3.4 px) would scale to about 8 px at this view; links 1-2, 2-3 and 4-5 measure 7.5–8.0 px. Link 3-4 (14.9 px) is unexplained.
    - The held-out matches are drawn from inliers already accepted within the 10 px radius, so the gate partly bounds the P95. The four links hold out 3, 4, 6 and 13 matches (26 pooled), so a per-link P95 is close to that link's maximum. The residuals include both features' localization noise, so they are a noise floor, not the stitch error. Under the sky rotations the same terrain was 15–32 px apart ([Q-055](questions_open_topics.md#q-055---ground-ghosting-from-the-sidereal-drift-between-panels)).
  - `test_real_ground_align.py` passes in 65 s. It asserts that every adjacent pair of `pano16-denoise` links and that the sky solution is unchanged after a save and reload, and it records the numbers.
  - Full suite: 641 passed and 39 skipped. One known failure and 7 collection errors come from the missing `tools` module and predate this branch. Ruff clean. mypy reports 26 errors, the same as `main` at `3237953` (the plan's 22 was out of date). An earlier 27th error in `tests/integration/test_sky_ground_project.py:280`, where `replace` got a `GroundSolution | None`, was fixed in the final-review fix wave.
- **Related:** [Q-055](questions_open_topics.md#q-055---ground-ghosting-from-the-sidereal-drift-between-panels), [Q-057](questions_open_topics.md#q-057---ground-solution-staleness-does-not-follow-the-sky-solution), [design Section 7.2](docs/superpowers/specs/2026-12-04-sky-ground-workflow-design.md#72-ground-layer).
- **Next:** Owner: review the numbers and approve the merge of `sg2-ground-stitch`. Then S3 (two-layer composition), which will show whether 8–15 px of held-out residual leaves a visible ridge. If it does, refine the matches at full resolution.

## Entry Template

Copy this format into a new entry immediately above this template, preserving chronological order:

```markdown
### YYYY-MM-DD - Phase N - Status: short outcome

- **Changed:** Brief summary of useful work, or the attempted step if incomplete.
- **Verified:** Relevant commands/checks and their result; identify unavailable checks.
- **Related:** Question IDs, ADRs, or evidence paths; use "None" when appropriate.
- **Next:** One concrete next step and any blocker that affects it.
```

### 2026-11-25 - Phase 8D - Started: independent Bat and Wing RGB intake

- **Changed** Inventoried the local public library and Phase 8D candidates. Registered the fresh MOANA NGC 6995 Bat and Wing archives for a selection-only screen.
- **Verified** The three downloaded ZIPs have recorded SHA-256 values. Filesystem extraction uses .NET Deflate64 support. The initial FITS headers identify 60 s exposures at gain 90 and −14 °C.
- **Next** Qualify disjoint calibrated stacks, freeze the masks and spatial grids, and check whether at least two overlaps support the linked background comparison.

### 2026-11-25 - Phase 8D - Completed: Bat and Wing selection screen

- **Changed** Prepared five calibrated RGB stacks from 45 disjoint MOANA exposures and froze the candidate and model screen on training and selection blocks.
- **Measured** All ten links pass selection geometry at 0.104–0.162 native px P95. The maximum shared variation is 1.064 times the color floor. No triplet passes the coherence screen. On the best rejected triplet, the lowest Advanced selection error improves only 0.118% over Standard, below the documented margins. The final reserve stays sealed.
- **Verified** The separate build of all five stacks, reversed-order selection and both Lagoon and M33 reference controls match byte for byte. Fifteen focused tests, Ruff, scoped mypy and Poetry lock validation pass. [Evidence and replay](output/phase8d-rgb-network-20261125/README.md)
- **Next** Obtain a fresh calibrated RGB mosaic with coherent spatial variation across several overlaps. Q-029 remains open.

### 2026-11-25 - Phase 8D - Started: ZTF broadband archive intake

- **Changed** Queried the public IRSA ZTF archive at eight fixed diffuse fields. Registered the North America Nebula candidate on two telescope fields and three UTC dates before retrieving images.
- **Verified** The fixed metadata screen identified 18 separate i, r and g exposure IDs, three per panel. The two median footprint envelopes overlap by 17.87% before detector masks.
- **Next** Verify the archival science and mask products, make six native-r-scale panels and measure selection-only spatial coherence.

### 2026-11-25 - Phase 8D - Completed: ZTF and HST archive intake

- **Changed** Froze the six-panel ZTF metadata candidate from 28,188 index rows. Five of 36 FITS products were retrieved after direct and cutout attempts. Prepared four alternative ACS M51 RGB panels from twelve independent FLCs.
- **Measured** The ACS links have at most 96 of 128 required selection RGB samples and insufficient native stellar support. The largest measured shared span is 1.249 times the color floor, with a negative R–B correlation. The final reserve stays sealed.
- **Verified** The ZTF metadata choice, four rebuilt ACS TIFFs and reversed-order selection reproduce exactly. Fifteen focused tests, Ruff, scoped mypy and Poetry lock validation pass. [Archive results and replay](docs/phase-8d.md#ztf-archive-intake-and-hst-m51-fallback)
- **Next** Complete retrieval of the frozen ZTF science images and masks. Q-029 remains open.

### 2026-11-25 - Phase 8D - Started: frozen ZTF product recovery

- **Changed** Rechecked the five prior products against their recorded checksums and consolidated them in a new recovery directory. Retained all 18 frozen exposure identities.
- **Verified** Recovered the missing May 23 field 730 i-band mask. All three science and mask pairs now agree exactly at four corners and the center, with gain 6 e−/ADU. The first RGB panel is ready for preparation.
- **Next** Continue archive recovery for the remaining exposures and prepare the six-panel network if the complete data become available.

### 2026-11-25 - Phase 8D - Completed: ZTF acquisition restored

- **Changed** Recovered the 31 missing science and mask products from IRSA while preserving the frozen 18-exposure set. A sequential transfer pass and two longer retries completed the acquisition.
- **Verified** All 36 full detector rasters passed the recorded identity and file-size checks. The prior 70-second transfer limit had truncated two otherwise successful science responses. The final receipt identifies all six complete panels. [Source products and hashes](output/phase8d-ztf-recovery-20261125/verified-pass.json)
- **Next** Rebuild all six panels in two destinations and run the frozen selection screen.

### 2026-11-25 - Phase 8D - Completed: recovered ZTF RGB selection

- **Changed** Rebuilt the six frozen panels with source-detection mask bits 1 and 11 retained. All old covered RGB values remain exact. The initial zero-mask run is preserved for diagnosis.
- **Measured** All 15 links pass selection geometry at 0.051–0.088 native px P95. The largest shared variation is 0.180 times the color floor, so no triplet advances. Standard is the selection-only choice on the highest-ranked rejected triplet. The final reserve stays sealed.
- **Verified** The revised preparation and selection, both Lagoon controls and the M33 veto replay byte for byte. All 54,123,707 covered green anchor samples agree with their original rasters. Fifteen focused tests, Ruff, scoped mypy and Poetry lock validation pass. [ZTF evidence and replay](docs/phase-8d.md#recovered-ztf-north-america-nebula-network)
- **Next** Screen a calibrated one-shot-color mosaic with simultaneous broadband RGB and shared spatial support. Q-029 remains open.

### 2026-11-25 - Phase 8D - Orion OSC archive intake

- Verified the public JF1960 Orion 2 × 2 archive and its updated single-channel Bayer master files. Identified 233 independent 90 s science records and froze 28 for four native-grid stacks. The shared flat's bias treatment is undocumented, so the protocol reserves a selection-only bias-subtraction sensitivity check. [Frozen protocol and archive identities](output/phase8d-osc-intake-20261125/protocol.md)

### 2026-11-25 - Phase 8D - Completed: Orion OSC network screen

- **Changed** Rebuilt the same 28 observations with strict edge-supported catalog solutions. Retained the raw archive WCS preparation and replay for comparison.
- **Measured** Four overlaps qualify at 0.098–0.138 native px P95. The largest qualified shared span is 0.620 times the RGB color floor, rising to 0.708 in the flat-bias check. Both fall below 2.0. The four-link selection retains Standard at mean RGB P95 `5.35829e-4`. The closest Advanced model raises the mean by 0.25% and worsens the p21 / p22 link by 2.48%. The final reserves stay sealed.
- **Verified** The four TIFFs and masks, metadata, star catalogs and model reports match the separate reversed-order replay. Both Lagoon Standard controls and the M33 stellar veto reproduce byte for byte. Fifteen focused tests, Ruff, scoped mypy and Poetry lock validation pass. [Orion evidence and repeat command](output/phase8d-osc-intake-20261125/README.md)
- **Next** Verify the broadband optical configuration and matched calibration of Corsec's four-panel Elephant Trunk observations. Q-029 remains open.

### 2026-11-25 - Phase 8D - Completed: Elephant Trunk archive intake

- **Changed** Recorded Corsec's linked AstroBin capture details and inventoried four independently exposed pointings with 960 listed 120 s lights. The published record supports broadband OSC and leaves the per-exposure filter state unspecified.
- **Measured** Checked all 240 calibration headers. The 120 s master dark supports the cold detector setup. The closest flat and short dark differ by 9.1 °C, leaving the warm additive correction unverified. Selection and final scoring remain closed.
- **Verified** Independently retrieved and verified 37 complete FITS files, 240 calibration header ranges and both receipts. The frozen Lagoon Standard and M33 stellar-veto controls verify. Eleven focused tests, intake lint and documentation link checks passed. [Intake and repeat command](output/phase8d-corsec-intake-20261125/README.md)
- **Next** Find a public broadband OSC dataset with a documented flat additive correction. Q-029 remains open.

### 2026-11-25 - Phase 8D - Completed: public broadband calibration archive search

- **Changed** Inventoried 12 MILAN release packages and checked nine archive directories and FITS members across the 3AM and MILAN sources.
- **Measured** The nine audited observation ZIPs list 4,677 FITS images and zero named calibration companions. The five tested 3AM nebular samples use the LP dual-band mode. The broadband M31 example has a single light folder. MILAN's three nearby sessions provide no verified optical flat calibration. No candidate advances to selection or final scoring.
- **Verified** The second destination reproduces the archive receipt and all 27 retrieved byte ranges. The two Lagoon controls and M33 veto match their frozen reports. Eleven focused tests and the intake lint and link checks pass. [Results, source identities and repeat command](output/phase8d-broadband-calibration-intake-20261125/README.md)
- **Next** Find a public GROND run with traceable optical flats and overlapping simultaneous g′, r′ and i′ observations. The OB #8 feasibility check found a nearest indexed flat 169.4 days later. Q-029 remains open. [GROND preflight](output/phase8d-broadband-calibration-intake-20261125/README.md#grond-optical-follow-up)

### 2026-11-25 - Phase 8D - Completed: GROND optical calibration and geometry intake

- **Changed** Retrieved two independently exposed GROND triplets with same-night optical calibrations. J1016+0419 supplied only four selection stars on its best link. The flat-first archive shortlist of 3,949 rows supplied the dense 2XMMJ1745-2902 retry.
- **Measured** All 28 dense-field FITS files match the optical detector configuration. The calibration retains 10 g′, 10 r′ and 11 i′ flats. The three native r′ links pass at 0.1029–0.1315 px P95 on 49–56 selection stars each. RGB model selection and final blocks remain reserved.
- **Verified** Both original and reversed replays match the raw source files, decompressed FITS, signed calibrated channels, binary masks and geometry results. Both Lagoon controls and the M33 stellar veto verify. Eleven focused tests and experiment lint and link checks pass. [GROND source manifests, table and replay](output/phase8d-grond-flat-first-20261125/README.md)
- **Next** Register the simultaneous g′ and i′ channels onto r′ and measure the training and selection RGB coherence of the dense triplet. Q-029 remains open.

### 2026-11-25 - Phase 8D - Completed GROND RGB selection screen

- **Changed** Registered the three simultaneous optical channels of the dense GROND field and froze the common relative reference, coverage, source masks and spatial split. The inter-panel r′ and cross-channel geometry pass all nine checks at 0.086–0.177 native px P95.
- **Measured** Zero links meet the RGB coherence intake. The shared spans reach 0.374–0.609 times the color floor, with a negative channel-pair correlation on every link. Standard survives the selection diagnostic. The unity-gain offset reduces the mean by 0.0096% and worsens two links. The free-gain fits lack rank. The final reserve stays sealed.
- **Verified** Image arrays, coverage masks, geometry and selection receipts replay byte for byte in reversed panel order. The two Lagoon Standard controls and the M33 stellar veto verify. Eleven focused tests and experiment lint pass. [Source identities, per-link table and repeat commands](output/phase8d-grond-rgb-20261125/README.md)
- **Next** Screen a fresh same-session broadband OSC mosaic with matched calibration for coherent RGB background variation on at least two overlaps. Q-029 remains open.

### 2026-11-25 - Phase 8D - Completed Canon Whirlpool OSC selection

- **Changed** Audited nine Canon archives and sampled 24 independent CR2 lights and 18 calibration frames. Froze the same-session Whirlpool triplet after the Jellyfish samples left an ISO 100 flat additive reference unverified. Used the same-frame shielded pedestal for the warmer Whirlpool flats.
- **Measured** The strict absolute solve for the middle panel misses 1.0 px. A training-only relative retry qualifies all three native links at 0.429–0.479 px P95. The shared spans reach 0.611–0.999 times the color floor. Standard survives selection, the unity-gain plane raises the mean by 0.482%, and final blocks stay sealed.
- **Verified** The independent second destination reproduces all 42 source frames, calibrated arrays, masks and receipts. Both Lagoon Standard controls, the M33 veto, 11 focused tests and Ruff pass. [Canon measurements and rerun](output/phase8d-osc-session-20261125/README.md)
- **Next** Inspect the remaining Jellyfish calibration headers for an ISO 100 additive reference. Q-029 remains open.

### 2026-11-25 - Phase 8D - Completed Jellyfish ISO 100 calibration audit

- **Changed** Read the full Jellyfish CR2 calibration inventory and five companion archive inventories. Verified the PixInsight project descriptor and retained only its process classes and FITS keyword names in the receipt.
- **Measured** The 17 Jellyfish flats are ISO 100 at 2.5 s and 21–22 °C. Its 28 additive files are ISO 800 at 11 °C. The other unique additive files are ISO 1600. The 132 distinct calibration identities yield zero ISO 100 matches. Both RGB reserves stay sealed.
- **Verified** The reversed independent fetch matches all ZIP tails, compressed ranges, decoded prefixes, the project descriptor and the report. Nine complete earlier CR2 hashes and metadata agree. Both Lagoon Standard controls, the M33 veto, 11 focused tests and Ruff pass. [Sources, measurements and repeat command](output/phase8d-jellyfish-calibration-20261125/README.md)
- **Next** Measure same-frame pedestal repeatability in the shielded detector border of the original ISO 100 flats. Q-029 remains open.

### 2026-11-25 - Phase 8D - Completed Jellyfish shielded pedestal repeatability

- **Changed** Recovered all 17 original ISO 100 flats in two destinations. Froze native Bayer phases and two independent strips in the Canon 40D optical-black margin.
- **Measured** The strip agreement is 0.386 DN P95. The preferred same-frame phase estimator predicts the held row bands at 0.959 DN P95. The G1 frame-to-frame span is 1.021 DN and the other phase spans are 0.125–0.156 DN. The active-area additive term remains unverified and both RGB reserves stay sealed.
- **Verified** The reversed independent replay matches all complete CR2 hashes and measurement receipts. The two Lagoon Standard controls, M33 veto, 11 focused tests and Ruff pass. [Measurements, source identities and repeat command](output/phase8d-jellyfish-pedestal-20261125/README.md)
- **Next** Test whether the observed illumination span constrains a residual active-area additive term on reserved calibration frames. Q-029 remains open.

### 2026-11-25 - Phase 8D - Completed Jellyfish active-area fit check

- **Changed** Froze disjoint 9/4/4 flat assignments and 591 detector tiles. Fit zero-intercept and free-intercept responses after the measured shielded pedestal.
- **Measured** The free intercept reduces reserve mean frame P95 from 9.667 to 7.484 DN and worsens one reserved frame. The independent training-half map differences reach 492–920 DN P95. The independent reserve fit agrees in spatial ranking with the full-training fit and differs by 105–200 DN P95. Shifting the illumination zero changes the inferred additive map without a measurable prediction change. Both RGB reserves stay sealed.
- **Verified** Two independent source directories and reverse decode reproduce both receipts and all 17 complete CR2 hashes. Both Lagoon controls, the M33 veto, 11 focused tests and Ruff pass. [Method scores and reproduction](output/phase8d-jellyfish-flat-leverage-20261125/README.md)
- **Next** Obtain and assess an independent ISO 100, 2.5 s zero-light sequence at 21–22 °C from the original detector. Q-029 remains open.

### 2026-11-25 - Phase 8D - Completed Jellyfish zero-light archive search

- **Changed** Verified Canon MakerNote body identity across the remaining 677 CR2 headers in the six public archives and checked the project's local CR2 and ZIP inventory.
- **Measured** All 809 distinct archive identities share the reference body. The only ISO 100, 2.5 s and 21–22 °C files are the 17 illuminated flats. No verified matched zero-light sequence is available in the checked sources. Jellyfish stays at calibration intake and both RGB reserves stay sealed.
- **Verified** The independent reverse fetch reproduces the six ZIP tails, 677 source ranges, decoded prefixes and the search receipt. Both Lagoon Standard controls, the M33 stellar gain veto, 11 focused tests and Ruff pass. [Results and repeat commands](output/phase8d-jellyfish-zero-light-20261125/README.md)
- **Next** Obtain an independent series of capped CR2s from the original Jellyfish camera at the flat settings. Q-029 remains open.

### 2026-11-26 - Phase 8D - Screened independent SkyMapper DR4 RGB observations

- **Changed** Switched to a different public source. Froze nine independent SkyMapper g/r/i exposures around Rho Ophiuchi and prepared three linear RGB CCD footprints with separate archive-derived masks. The optional Jellyfish receipt checker rejects its two real controls as expected.
- **Measured** Three SkyMapper links supply 272–305 selection sky samples each. Zero qualify on native stellar geometry. Shared spatial-to-color ratios range from 0.02530 to 0.03999. The free-gain designs lack rank and final samples stay sealed.
- **Verified** Reverse retrieval matches the decoded FITS and mask arrays, stable FITS metadata, TIFFs, masks and selection measurements. File hashes differ with download timestamps and the source science header checksums are invalid. Both Lagoon controls, the M33 veto, 11 focused tests and Ruff pass. [Input identities, results and repeat commands](output/phase8d-skymapper-intake-20261125/README.md)
- **Next** Screen larger public CFHT MegaCam Elixir g′/r′/i′ footprints with retained sky for a qualified independent network. Q-029 remains open.

### 2026-11-26 - Phase 8D - Screened CFHT MegaCam M13 short exposures

- **Changed** Queried ten CADC fields and froze nine disjoint g/r/i exposures across three M13 CCD 12 dither groups. Applied the documented linear photometric conversion and retained separate binary coverage. Repaired two nominal p2 WCS seeds and fit one relative affine map per non-reference panel from training stars.
- **Measured** All three links pass native selection geometry at 0.270–0.331 px P95. The largest common background span is 1.712 times the color floor. Off ties Standard. The Advanced offset improves the mean by 1.202% and `5.034e-7`, below both gates. The reserves stay sealed.
- **Verified** Ten queries, nine detector arrays, stable FITS headers, native TIFFs, masks, relative fit and selection measures reproduce independently in reverse order. Both Lagoon controls, the M33 veto, 11 focused source tests and Ruff pass. [CFHT source identities, scores and rerun](output/phase8d-cfht-elixir-20261126/README.md)
- **Next** Screen adjacent CCD 13 of the short M13 dither sequence for coherent RGB links. Q-029 remains open.

### 2026-11-26 - Phase 8D - Verified M13 detector extension and closure evidence

- **Changed** Screened adjacent CCD 13 and all five dither groups on each of CCDs 12 and 13. Retrieved both red flat cutouts from the exact Elixir master. Replayed the two frozen NIRCam references and checked the existing beta 15 launchers.
- **Measured** Adjacent CCD 13 qualifies three geometry links and zero coherent RGB links. The five-dither screens qualify 19 of 20 geometry links and zero coherent RGB links. Off ties Standard in the diagnostics. Across 618 visible flat selection memberships, seven reach 2% and zero reach 3%. Final blocks stay sealed.
- **Verified** Independent replay matches 30 distinct science cutouts, both flat arrays, panel and mask outputs, affine fits and selection metrics. Both Lagoon controls and the M33 veto pass. The offscreen suite passes 259 with six skips. Both NIRCam report hashes match. Ruff, Poetry lock and beta 15 launcher hashes pass. [Evidence and outstanding gates](output/phase8d-completion-20261126/README.md)
- **Next** Qualify a fresh calibrated RGB network with two coherent links. Visible optical qualification and clean Windows acceptance also remain open.

### 2026-11-26 - Phase 8 - Closed on the verified beta 15 scope

- **Changed** Recorded the closure decision and the disposition of all six stages. Moved deferred Q-029 into the active topic register with revisit conditions.
- **Checked** Reviewed stage criteria against the recorded package and reference results and checked closure links. The last recorded source run passed 259 tests with six skips.
- **Next** Select the next milestone. Clean Windows acceptance and native redistribution review remain outstanding before portable publication.

### 2026-11-26 - Architecture review - Prepared refactoring candidates

- **Changed** Reviewed production hot spots across 65 commits. Prepared a temporary HTML report comparing plate-solve batch policy, photo preparation, live preview state, and sky preflight.
- **Checked** Traced current call paths against the relevant ADRs and regression tests. Checked the report's links and desktop and narrow layouts. This review did not require an application test run.
- **Next** Select a candidate through [Q-031](questions_open_topics.md#q-031---architecture-review-follow-up). The first recommendation is to consolidate shared plate-solve batch policy while preserving desktop partial results and CLI atomic publication.

### 2026-11-26 - Architecture review - Selected plate-solve batch policy

- **Changed** Recorded the owner's selection of the shared plate-solve batch candidate.
- **Checked** Traced the two batch entry points, the Phase 3.6 deadline contract, and existing desktop and CLI publication tests. The CLI currently checks reusable WCS on unselected panels before filtering explicit panel selections.
- **Next** Settle the targeted CLI scan scope in [Q-031](questions_open_topics.md#q-031---architecture-review-follow-up) before designing the shared module.

### 2026-11-26 - Architecture maintenance - Shared project plate-solve batch

- **Changed** Moved ordered solve execution, cancellation checks and job-budget stop handling into the Qt-free project module. The CLI checks reusable WCS only for explicitly selected panels. The desktop applies completed outcomes and the CLI publishes complete project copies atomically.
- **Verified** Reproduced the selected-panel failure before the fix. The regression passes after the fix. All 36 focused Windows source tests pass, including real solve diagnostics, desktop progress and retry, and CLI budget, cancellation and publication checks. Scoped Ruff and mypy pass.
- **Next** Run the full source suite and close [Q-031](questions_open_topics.md#q-031---architecture-review-follow-up).

### 2026-11-26 - Architecture maintenance - Verified plate-solve source changes

- **Verified** The full Windows offscreen source suite passed 261 tests with six skips. Four require optional OpenCV and two require a native OpenGL desktop. Ruff passed across source, tests and tools. Scoped mypy passed on all four changed Python files.
- **Resolved** Closed [Q-031](questions_open_topics.md#q-031---architecture-review-follow-up) and clarified the [CLI panel-selection contract](docs/phase-4a.md#prepare-a-project-without-the-desktop).
- **Handoff** Verification covers the source checkout. A portable build can be verified when this change is included in the next Windows package.

### 2026-11-26 - Phase 9 - Planned desktop undo and redo

- **Changed** Added the [four-stage development plan](docs/phase-9.md) and tracked the history budget in [Q-032](questions_open_topics.md#q-032---desktop-edit-history-budget).
- **Checked** Reviewed project mutations, session commands, editor resets, saved-state comparisons and partial solve publication. Checked the new plan links and milestone references.
- **Next** Begin 9A with the edit inventory and a panel-edit round trip through save, undo, redo and branch replacement.

### 2026-11-26 - Published the beta 16 source pre-release

- **Changed** Committed the shared plate-solve batch handling, selected-panel WCS inspection, Phase 8 records and reproduction tools, and Phase 9 plan. Published the source ZIP and its SHA-256 receipt from annotated tag `v0.1.0b16`. [GitHub pre-release](https://github.com/Batu-98/AstroMosaic/releases/tag/v0.1.0b16)
- **Verified** The Windows source suite passed 261 tests with six documented skips. Poetry lock validation, Ruff, scoped mypy, and the local Markdown link check passed. The downloaded source ZIP matched the published checksum.
- **Handoff** The desktop and CLI were built from the clean tagged source. Native desktop CPU and OpenGL checks and the packaged CLI passed the M13 plate-solve workflow. Confirmed launcher versions and SHA-256 hashes. [Release and build records](docs/windows-release.md#verification-status)
- **Next** Complete clean-machine acceptance and native redistribution review before publishing portable Windows downloads. Continue with Phase 9A. [Distribution tracking](questions_open_topics.md#q-005---application-licensing-and-distribution-model)

### 2026-11-26 - Architecture maintenance - Consolidated sky photo preparation

- **Changed** Moved photo eligibility, profile resolution, ICC reservations and full-grid correction fitting into [photo preparation](src/astromosaic/pipeline/photo_preparation.py). The sky renderer keeps source and WCS validation, framing, tile sampling and output publication.
- **Checked** The mixed-ICC control and SDSS M2 reproduced TIFF bytes, preview and detail samples and masks, WCS, peak reservations and fit diagnostics before and after the refactor. The M17 scientific FITS crop matched byte for byte. All 21 focused photo and preview tests passed, including aggregate ICC limits and cropped detail parity. Ruff and scoped mypy passed.
- **Next** Complete the full Windows source suite. [Photo workflow](docs/phase-8.md#8c-photo-color-and-exposure-workflow)

### 2026-11-26 - Architecture maintenance - Verified sky photo preparation

- **Verified** The full Windows offscreen source suite passed 263 tests with six documented skips. Four require optional OpenCV and two require a native OpenGL desktop. Ruff across source, tests and tools and scoped mypy passed.
- **Handoff** Verification covers the source checkout. The exact-output controls and the [photo workflow guide](docs/phase-8.md#8c-photo-color-and-exposure-workflow) document the shared preparation.

### 2026-11-26 - Architecture maintenance - Unified live preview state

- **Changed** Bound completed overviews to the project, layer, band and effective grid. Pending workers publish only to their own request. Detail follows the active overview identity. Crop Cancel restores its original overview and panel mutations are disabled during the draft.
- **Fixed** Retained the selected sky band across transient panel inspection. The live preview rebuilds when that band is still available.
- **Checked** All 21 focused offscreen tests and all four native Windows preview and viewport checks passed. Scoped mypy and Ruff passed. The existing composition highlight redraw issue is recorded in [Q-033](questions_open_topics.md#q-033---composition-overlap-highlight-at-detail-zoom).
- **Next** Finish the full source suite and replay the real SDSS M2 detail, crop and photo workflow.

### 2026-11-26 - Architecture maintenance - Verified live preview lifecycle

- **Verified** The Windows offscreen source suite passed 266 tests and skipped four optional OpenCV cases and two native OpenGL cases. The native Windows run passed all four selected CPU and OpenGL tests, including both OpenGL skips. Ruff and scoped mypy passed. Preview state also ran with Qt imports blocked.
- **Replayed** The native CPU view of real SDSS M2 data matched the resolved grid and tone at 1:1. A completed detail result was discarded after switching layers. Crop Cancel restored the original overview and the desktop photo TIFF matched the source reference byte for byte over 1,224,736 covered pixels.
- **Handoff** Verification covers the Windows source checkout. The [live preview and crop guide](docs/phase-3c.md#adaptive-framing-and-interactive-crop) records the updated workflow. The composition highlight follow-up remains in [Q-033](questions_open_topics.md#q-033---composition-overlap-highlight-at-detail-zoom).

### 2026-11-26 - Architecture maintenance - Separated sky preflight from render planning

- **Changed** Shared input, WCS, layout and destination validation between sky preflight and rendering. Preflight returns panel count, crop dimensions and channel count after scientific metadata and refinement eligibility checks.
- **Fixed** Preflight and export share the FITS suffix check for proposed scientific sky output. [Q-034](questions_open_topics.md#q-034---sky-preflight-output-suffix)
- **Checked** Reproduced both the unsupported-suffix mismatch and the unnecessary footprint work. All 55 focused source tests passed after the change. The real M17 FITS and wide RGB ZEA/TIFF cases returned identical CLI JSON before and after.
- **Next** Finish the full Windows source suite and the real photo and science output comparison.

### 2026-11-26 - Architecture maintenance - Verified sky preflight and render parity

- **Verified** The complete Windows offscreen source suite passed 266 tests with six skips. The native Windows run passed all four selected CPU and OpenGL tests, including both OpenGL skips. Four optional OpenCV cases were skipped. Ruff and scoped mypy passed.
- **Replayed** M17 and wide RGB ZEA returned identical preflight JSON without creating output. The mixed-ICC and SDSS M2 photo exports and the M17 scientific FITS control matched their prior files byte for byte.
- **Handoff** Verification covers the Windows source checkout. The [preflight documentation](docs/phase-4a.md#create-and-validate) and resolved [Q-034](questions_open_topics.md#q-034---sky-preflight-output-suffix) record the shared checks.

### 2026-11-26 - Desktop maintenance - Fixed overlap highlighting at 1:1

- **Changed** Applied the active overlap highlight to the overview and detail redraws in the viewport. The detail worker now delivers the original display frame. The viewport retains the displayed region and 1:1 label during either toggle.
- **Verified** The framebuffer regression failed before the fix on CPU and OpenGL and passed after it. The Windows source run passed 27 focused tests with two OpenGL skips and five native CPU and OpenGL tests, including both skips. Ruff and scoped mypy passed.
- **Replayed** The real Paranal composition matched the expected detail colors and coverage on native CPU and OpenGL in both toggle directions. A new detail computed while highlighting was enabled also restored the original colors on toggle off. The previous and current tint calculations matched in 273 tone cases.
- **Handoff** Closed [Q-033](questions_open_topics.md#q-033---composition-overlap-highlight-at-detail-zoom). Verification covers the Windows source checkout.

### 2026-11-26 - Desktop diagnosis - Measured panel import and sky preview latency

- **Measured** On Windows 11 with an i5-14600K and RTX 4070, the current source opened the saved two-panel TIFF project and finished panel inspection in about 20–26 ms. Adding those two real 6000 × 4000 RGB TIFFs from an empty project took 2.53 s. The foreground check scanned all 48 million source pixels and spent 1.74 s in TIFF tile reads and conversion.
- **Replayed** The native CPU viewport delivered its first proxy in 2.97–9.09 s and completed three previews in 11.13–18.29 s. The native OpenGL viewport delivered its first proxy in 2.60–2.95 s and completed two previews in 11.27–11.41 s. Each trial requested 232,030,391 source pixel positions across 240 TIFF windows, counting repeats. TIFF tile reads and conversion took 6.00–12.81 s. The three CPU M17 FITS control previews delivered a proxy in 71–115 ms. The OS file cache was managed by Windows throughout.
- **Located** The compositor reads a bounding rectangle of source pixels for each output tile. Its coarse, tone-reference, and adaptive passes repeat this work. OpenGL uploads and draws the resulting raster. [Earlier PA4 measurements](docs/phase-6.md#local-zea-geometry-and-performance-results) · [Adaptive preview design](docs/adr/0027-adaptive-sky-preview.md)
- **Next** Track bounded source reuse and separate first-frame and import timing in [Q-035](questions_open_topics.md#q-035---desktop-panel-import-and-sky-preview-latency). The local probe is `output/preview-load-diagnostic-20261126.py`. The comparison with PTGui uses the vendor's description of its OpenCL preview. [PTGui Panorama Editor](https://www.ptgui.com/whatsnew/110000)

### 2026-11-26 - Desktop preview - Accelerated sky sampling with OpenGL compute

- **Changed** Added worker-thread GPU interpolation for the sky overview, crop and 1:1 detail. Compatible contiguous TIFFs supply the requested source neighbors directly from the original file. No image cache is added. CPU interpolation remains available, and the scientific and photo export sampling continue through the CPU reference. [ADR-0031](docs/adr/0031-gpu-sky-preview-sampling.md)
- **Measured** On the same RTX 4070, the two linear TIFFs took 2.43–2.70 s for the complete GPU overview and 0.11–0.30 s for the first proxy over three runs. They supplied 2.98 million neighboring source samples per run. The previous warmed OpenGL runs took 11.27–11.41 s. The original UInt16 TIFF pair took 14.45 s on the first measured run and 2.35 s on repeat. Windows managed the file cache in every run.
- **Checked** The native Windows source matched CPU coverage and tone levels exactly for M17 FITS and the original PA4 TIFFs at overview and detail scales. Normalized RGB matched within `2e-7`. The real OpenGL close regression passed.
- **Next** Verify the local beta 17 executable and track cold-read and foreground import latency separately in [Q-035](questions_open_topics.md#q-035---desktop-panel-import-and-sky-preview-latency).

### 2026-11-26 - Windows handoff - Verified beta 17 GPU preview

- **Built** Clean local snapshot `64e03f2e5c92f3efcc0c817b505cedb9e31e15a6` from `poetry.lock`. The snapshot includes the pre-existing working tree edits. The desktop title and portable CLI both reported `0.1.0b17`. The versioned folders retain their matching runtimes and launcher checksums.
- **Verified** The copied desktop runtime built the real linear RGB TIFF preview in 8.88 s with CPU sampling and 2.11 s with GPU sampling. The first proxy took 2.17 s and 0.13 s respectively. Coverage and tone were identical, and the largest normalized RGB difference was `1.49e-8`. The GPU preview cancelled after its proxy and completed on retry. The copied CLI matched the M17 reference science samples, coverage, WCS and units. [Windows build record](docs/windows-release.md#verification-status)
- **Source checks** 267 tests passed and nine were skipped in the offscreen suite. Three separate native tests checked GPU overview, detail and OpenGL cleanup. Ruff, scoped mypy, Poetry lock and documentation checks passed. All 87 production files matched the build snapshot.
- **Next** Track cold-file first-frame timing and foreground import in [Q-035](questions_open_topics.md#q-035---desktop-panel-import-and-sky-preview-latency).

### 2026-11-26 - Desktop settings - Added the GPU acceleration preference

- **Changed** Added **Settings → GPU Acceleration** as an application preference. A fresh profile enables acceleration and saved choices apply at startup. Turning it off immediately switches the visible preview to the CPU viewport and controls sampling for upcoming previews. `--cpu-preview` overrides the preference for one session.
- **Checked** Native Windows tests covered the default, cancellation, persisted choices, active frame preservation, hardware sampling and simulated OpenGL failures. The M17 preview fell back to CPU without changing the enabled preference. Ruff, scoped mypy, and the Poetry lock check passed.
- **Next** Build and verify the local beta 18 Windows launchers.

### 2026-11-26 - Windows handoff - Verified beta 18 GPU settings

- **Built** The desktop and CLI came from clean local commit `46db79eb0faeafde911ede4ffc6e250452a9346e` using `poetry.lock`. The launcher title and console both reported `0.1.0b18`. [Windows build record](docs/windows-release.md#verification-status)
- **Verified** The copied desktop used GPU sampling for M17 with fresh preferences. The real settings dialog switched the active frame to CPU, retained the new setting after reopening, and allowed GPU reactivation. Simulated OpenGL initialization and upload failures led to CPU preview with the preference still enabled. The startup CPU override also completed the preview. The copied CLI matched the reference M17 scientific samples, coverage, WCS and units.
- **Source checks** Nine offscreen desktop tests and seven native Windows tests passed. Ruff, scoped mypy, the lockfile and documentation links passed. All 87 production files matched the build snapshot.
- **Next** Continue tracking cold-file first-frame timing and foreground import in [Q-035](questions_open_topics.md#q-035---desktop-panel-import-and-sky-preview-latency).

### 2026-11-26 - Desktop preview - Added the resolution scale selector

- **Changed** Added **Resolution Scale** to the preview toolbar. It starts at 50% and offers 25%, 50%, 75%, and 100% of the viewport-based overview. Selecting a new value rebuilds an open preview. The fixed tone reference, full-resolution detail and export geometry remain independent of the scale.
- **Checked** The native Windows M17 preview produced the expected relative dimensions. Existing GPU settings, CPU fallback and viewport checks passed. The numerical preview check compares dimensions, tone reference, and full-resolution detail with the export.
- **Next** Verify the local beta 19 Windows launchers.

### 2026-11-26 - Windows handoff - Verified beta 19 preview resolution scale

- **Built** The desktop and CLI came from clean local commit `8bae256120eef68036058de45db319ab1ad12e22` using `poetry.lock`. The desktop title and CLI both reported `0.1.0b19`. [Windows build record](docs/windows-release.md#verification-status)
- **Verified** The copied CPU and OpenGL desktop runtimes both started at 50% and rebuilt M17 at all four settings. The longest edges were 128, 256, 384 and 512 pixels. The selector stayed visible at the compact width. The output grid and tone reference matched across all four scales. The copied CLI matched the M17 reference samples, coverage, WCS and units.
- **Source checks** Twenty-seven offscreen tests and eight native Windows tests passed. The real Paranal foreground and composition previews halved their overview dimensions while retaining their output grids and tone references. Ruff, scoped mypy, Poetry lock and documentation checks passed.
- **Next** Continue tracking cold-file first-frame timing and foreground import in [Q-035](questions_open_topics.md#q-035---desktop-panel-import-and-sky-preview-latency).

### 2026-11-26 - Phase 9A - Added desktop project undo and redo

- **Changed** Added a Qt-free project history cursor, operation labels and desktop shortcuts. Panel batches retain their automatic foreground results in a single entry. Other accepted project changes use the same commit path. Save updates the clean checkpoint independently of history. [Edit inventory](docs/phase-9.md#9a-desktop-edit-inventory)
- **Checked** The Windows panel regression verifies add, save, remove, undo, redo and a new terminal relink branch. It also covers rejected edits, failed save and open, cancelled discard, native text shortcuts and project lifecycle transitions.
- **Verified** The Windows offscreen suite passed 271 tests with nine skips. A focused rerun of the affected desktop workflows passed 22 tests. Six native tests passed, including the history workflow and two real-data GPU previews. Ruff, scoped mypy, Poetry lock validation and documentation links passed.
- **Next** Implement local draft history and verify dependent project state in Phase 9B. Retention measurement stays open in Q-032. Portable package acceptance is scheduled for 9D. [Phase 9 gates](docs/phase-9.md#delivery-stages) · [History budget](questions_open_topics.md#q-032---desktop-edit-history-budget)

### 2026-11-26 - Phase 9B - Added mask and terrain draft undo and redo

- **Changed** Reused the project cursor for dialog-local mask grids and terrain observations. Brush strokes, horizon gestures, mask reset and completed point operations each create one step. Restoring draft points invalidates fitted evidence. History navigation refreshes the sky band list before enabling sky preview and export.
- **Verified** The external mask and WCS sidecar recover on Undo. Redo restores the authored grid and invalid sidecar diagnostic. The real Oxford fit and Paranal composition replays cover restored points, fit validity and export availability. The crop and photo replay restores the output grid, crop locks and profile, exposure and brightness settings. Six native Windows tests passed with OpenGL enabled. Both real terrain tests also passed with CPU preview. [9B verification](docs/phase-9.md#9b-editor-history-verification)
- **Source checks** The full Windows offscreen suite passed 272 tests. Four optional OpenCV cases and five native OpenGL cases were skipped. Ruff, scoped mypy, Poetry lock validation and 60 local documentation links passed.
- **Next** Qualify worker revision and external reference handling and measure retained entries and bytes. The Windows build gate is scheduled for 9D. [9C gate](docs/phase-9.md#9c---worker-results-references-and-resource-limits) · [Q-032](questions_open_topics.md#q-032---desktop-edit-history-budget)

### 2026-11-26 - Phase 9C - Bounded history and guarded worker replay

- **Changed** Tagged desktop jobs by launch revision and rechecked saved references during history navigation. Partial solve replay restores the accepted WCS without rerunning the solver. Each project or draft history keeps up to 100 steps or 8 MiB of accounted values.
- **Checked** A cancelled solve with one attachment and a cancelled solve with none preserve the expected cursor and sidecar identities. A missing sidecar blocks sky preview and export. The bounded 384 × 384 draft retained 55 of 160 steps and its Python allocation peak was 8,568,146 B. [9C results](docs/phase-9.md#9c-worker-and-retention-verification)
- **Next** Compare real sky and mixed exports across the restored states in source and portable Windows runtimes. [9D gate](docs/phase-9.md#9d---end-to-end-windows-acceptance)

### 2026-11-26 - Phase 9D - Verified source export parity

- **Verified** Native Windows CPU and OpenGL source runs each replayed M17 FITS, PA4 photo TIFF and Paranal composition at baseline, edited, undone and redone states. The standalone source CLI matched all three edited products. Supported old and current manifests reopened with empty history. [9D results](docs/phase-9.md#9d-windows-acceptance-results)
- **Source checks** The offscreen suite passed 275 tests with nine skips. A separate native Windows run passed 11 checks, including all five OpenGL skips. The isolated OpenCV run passed five checks, including the four OpenCV skips. Ruff, scoped mypy and Poetry lock checks passed.
- **Next** Run the same replay with the copied beta 20 desktop runtime and compare the portable CLI outputs.

### 2026-11-26 - Phase 9 - Closed on verified Windows beta 20

- **Built** The desktop and CLI came from clean commit `f7035a89ef478a8f9be7a2d5018cfaa419cd34bc` using `poetry.lock`. Both launchers reported `0.1.0b20`. Their versioned folders retain the matching runtimes, build times and launcher SHA-256 values. [Build records](docs/windows-release.md#verification-status)
- **Verified** The copied desktop replay matched all three source workflows with CPU and OpenGL. The copied CLI matched the saved scientific, photo and mixed edits. Source verification passed 275 offscreen tests, 11 native tests and five isolated OpenCV checks. [Acceptance results](docs/phase-9.md#9d-windows-acceptance-results)
- **Handoff** The guide includes the shortcuts, session lifetime and retention limits. Public portable distribution stays tracked in Q-005. [Desktop guide](docs/guide.md#run-the-desktop-app) · [Distribution tracking](questions_open_topics.md#q-005---application-licensing-and-distribution-model)

### 2026-11-26 - Desktop architecture - Reviewed UI layout and appearance

- **Reviewed** The desktop defines Qt Widgets layouts in Python. [Appearance](src/astromosaic/ui/appearance.py) owns the shared palettes and stylesheet. [ProjectWindow](src/astromosaic/ui/project_window.py) assembles the workspace and coordinates project state and jobs.
- **Checked** Four Windows offscreen tests passed for the panel table, theme persistence, GPU preference and preview resolution. The current application source files match the beta 20 build revision.
- **Handoff** The [desktop guide](docs/guide.md#run-the-desktop-app) documents the current controls and menu paths.

### 2026-11-26 - Desktop documentation - Added the UI architecture report

- **Documented** Added the [desktop UI report](docs/desktop-ui-report.md) with source locations for the theme, workspace, dialogs and jobs, plus the beta 20 verification evidence.
- **Checked** Reviewed the report against the current source and verified all 26 relative links and their heading anchors.

### 2026-11-27 - Desktop design - Compared Codex skills for PySide6

- **Researched** Compared installable design and engineering skills against the existing Qt Widgets desktop. [PySide6 skill research](docs/pyside6-skill-research.md)
- **Checked** Verified the leading candidate's published source, license, notices and skill directory at the reviewed revision. Installation and runtime checks were outside this research task.
- **Next** If a desktop design review is requested, begin with a read-only audit of the current workspace and theme.

### 2026-11-27 - Desktop design - Started the Qt Widgets audit

- **Installed** Added The Qt Company's `qt-ui-design` version 1.1 at user scope. The files match the pinned upstream revision and Codex reports the skill enabled.
- **Audited** Native Windows checks on the public M17 project identified a Tab loop in the panel table, pointer-only preview navigation, incomplete settings names and a compact-height limit with the Command Panel open. Both preview backends and both themes were exercised, and eight focused source tests passed. [Desktop UI audit](docs/desktop-ui-audit.md)
- **Next** Restore normal Tab traversal from the panel table with cell keyboard editing intact. [Q-036](questions_open_topics.md#q-036---desktop-keyboard-access-and-compact-layout)

### 2026-11-27 - Desktop keyboard - Fixed panel table traversal

- **Changed** Tab and Shift+Tab now leave the panel table through the normal workspace focus order.
- **Checked** The new traversal assertion failed before the change. Native and offscreen checks passed after it, including arrow navigation, Space on the Sky checkbox and F2 cell editing. The desktop history regressions also passed.
- **Next** Add keyboard pan, zoom and fit to the shared preview surface. [Q-036](questions_open_topics.md#q-036---desktop-keyboard-access-and-compact-layout)

### 2026-11-27 - Desktop keyboard - Added preview navigation

- **Changed** The loaded preview accepts Tab focus and shows a focus outline. Arrow keys pan, plus or equals and minus zoom, and Home fits the view. The keyboard and mouse share zoom limits and view-change events. [Desktop shortcuts](docs/guide.md#run-the-desktop-app)
- **Checked** The focus regression failed before the change. Seven scoped offscreen checks passed with two expected OpenGL skips. All ten focused native checks passed, including both preview backends and focus retention after OpenGL fallback. Ruff, scoped mypy and Poetry lock validation passed.
- **Next** Exercise the changed workflow in the beta 21 Windows bundle. [Windows build procedure](docs/windows-release.md#build-portable-windows-packages)

### 2026-11-27 - Windows handoff - Verified beta 21 keyboard navigation

- **Built** The desktop and console came from clean commit `98dec2e48d1ec9b2a41af9387b6c0b2c29d88479` using `poetry.lock`. The production desktop title and console version reported `0.1.0b21`. Both versioned folders include their matching runtime and launcher checksum. [Windows verification status](docs/windows-release.md#verification-status)
- **Verified** The copied desktop runtimes matched the source on the M17 keyboard workflow with CPU and OpenGL. They verified table traversal and editing, pan, zoom, fit, 1:1 detail, and visible preview focus in both themes. The source CPU run also passed at simulated 150% scale. The copied CLI validated M17. Input and manifest hashes matched before and after the desktop checks.
- **Source checks** The offscreen suite passed 275 tests. All five OpenGL skips passed in the separate native run. Four optional OpenCV tests were skipped in this environment.
- **Next** Address the settings control names, solver dialog focus order, interactive crop keyboard workflow and compact layout. [Q-036](questions_open_topics.md#q-036---desktop-keyboard-access-and-compact-layout)

### 2026-11-27 - Desktop accessibility - Fixed settings names and tab order

- **Changed** Gave the ICC, WCS and FITS mask file fields and their buttons distinct accessible names. Plate Solve Settings now constructs the ASTAP, Gaia DR3 and Solve Limits groups in visual order.
- **Checked** Both regressions failed before the fixes and passed with the offscreen and native Windows Qt platforms. The solver settings test also saved, reopened and cancelled a path check. Ruff, scoped mypy and Poetry lock validation passed.
- **Next** Verify the beta 22 desktop package and its Windows accessibility names. [Q-036](questions_open_topics.md#q-036---desktop-keyboard-access-and-compact-layout)

### 2026-11-27 - Windows handoff - Verified beta 22 settings accessibility

- **Built** The local desktop and console came from clean commit `b29530b339dd09d1f722a48685d1da8e49bbc00c` using `poetry.lock`. The production desktop title and console reported `0.1.0b22`. The two launchers match their recorded SHA-256 checksums. [Windows verification](docs/windows-release.md#verification-status)
- **Source checks** The focused offscreen suite passed 31 tests. Both accessibility regressions also passed in native Windows Qt. Ruff, scoped mypy and Poetry lock checks passed.
- **Verified** Windows UI Automation reported the named ICC, WCS and mask controls on the production launcher. The copied desktop runtime matched all 81 application modules and verified the control names, Tab and Shift+Tab transitions, and Escape dismissal on the M17 project. The bundled CLI validated M17 and the input hashes matched. Narrator speech remains unchecked.
- **Next** Add a keyboard workflow for the live crop. [Q-036](questions_open_topics.md#q-036---desktop-keyboard-access-and-compact-layout)

### 2026-11-27 - Desktop accessibility - Added keyboard crop editing

- **Changed** Edit Crop focuses the loaded canvas. The arrow keys move the draft, Shift+arrows resize it, and Ctrl+arrows pan. Esc restores the preceding preview. Keyboard and pointer edits share output-pixel boundaries. [Desktop guide](docs/guide.md#run-the-desktop-app)
- **Checked** Thirteen focused offscreen checks passed with two OpenGL skips. Six native tests passed, including both preview backends. The project regression exercised keyboard cancel, mouse and keyboard edits, apply, and undo and redo. Ruff, scoped mypy and the Poetry lock check passed.
- **Next** Verify the keyboard crop in the beta 23 Windows bundle. [Windows build procedure](docs/windows-release.md#build-portable-windows-packages)

### 2026-11-27 - Windows handoff - Verified beta 23 keyboard crop

- **Built** Both local launchers came from clean commit `5cd663c2ebd55b2ce7d4039e76388b4953a2793b` using `poetry.lock`. The desktop title and CLI report `0.1.0b23`. Both versioned folders contain their matching runtime and verified SHA-256 records. [Windows verification](docs/windows-release.md#verification-status)
- **Verified** Source and copied Windows runtimes selected the same M17 crop at x 20, y 18 with a size of 986 × 1287 output pixels on CPU and OpenGL. They exercised keyboard focus, reset, movement, resize, pan, cancel, apply, undo and redo. The input hashes matched and the copied CLI validated the project.
- **Next** Review the compact workspace height. [Q-036](questions_open_topics.md#q-036---desktop-keyboard-access-and-compact-layout)

### 2026-11-27 - Desktop accessibility - Fit the Command Panel on short displays

- **Changed** Let the command transcript shrink to two font-relative lines, put the selectable working folder beside command status, and aligned workspace progress and cancellation in one row. The preview keeps a visible canvas, and crop bounds share a row with the full grid size. [Desktop guide](docs/guide.md#run-the-desktop-app)
- **Checked** The new layout regression passed on offscreen and native Windows Qt. At 14 pt and 150% simulated Qt scale, the previous source required 842 logical px when idle and 884 while building M17. The updated source held the requested 800 × 650 through preview building and crop editing. Ruff, mypy, and the Poetry lock check passed.
- **Next** Verify the same workflow in the local beta 24 Windows bundle. [Windows build procedure](docs/windows-release.md#build-portable-windows-packages)

### 2026-11-27 - Windows handoff - Verified beta 24 compact workspace

- **Built** Both local launchers came from clean commit `4e8245f8f83502aa9284fd620ab92db09ac5398f` using `poetry.lock`. The desktop title and CLI version report `0.1.0b24`, and both launcher SHA-256 checksums match their build records. The subsequent source commits update desktop tests and the Plate Solve guide. [Windows verification](docs/windows-release.md#verification-status)
- **Source checks** The full offscreen suite passed 277 tests with nine skips. The compact layout regression also passed on native Windows Qt at 150% simulated scaling.
- **Verified** Source and copied desktop runtimes held 800 × 650 logical px at 14 pt and 150% simulated Qt scale in both themes with CPU and OpenGL. M17 preview building, two transcript lines, job controls, keyboard crop editing and `session status` passed. The original input hashes matched and the copied CLI validated the same project.
- **Next** Improve the visual distinction between enabled, disabled and selected controls. The Windows Narrator walkthrough remains open. [Q-036](questions_open_topics.md#q-036---desktop-keyboard-access-and-compact-layout)

### 2026-11-27 - Desktop accessibility - Distinguished control states by shape

- **Changed** Gave disabled buttons and selectors dashed borders, added selection lines above and below panel cells, and marked the table and preview divider with a three-part grip. [Desktop guide](docs/guide.md#run-the-desktop-app)
- **Checked** Native Qt captures on M17 confirmed that the lines follow keyboard selection and that the divider still resizes the two panes. The disabled Build Preview label measured 4.98:1 in dark and 5.57:1 in light. The selection lines and grip stayed above 3:1 in both themes after simulated deuteranopia. [Control-state results](docs/desktop-ui-audit.md#some-control-states-are-difficult-to-distinguish)
- **Next** Verify the local beta 25 Windows bundle. [Windows build procedure](docs/windows-release.md#build-portable-windows-packages)

### 2026-11-27 - Windows handoff - Verified beta 25 workspace appearance

- **Built** Both launchers came from clean commit `692eca3b4a2c80e9bb510bb4058c25a2c29060e6` using `poetry.lock`. The desktop title and CLI version report `0.1.0b25`. Both launchers match their recorded SHA-256 checksums. [Windows verification](docs/windows-release.md#verification-status)
- **Source checks** The desktop offscreen suite passed 55 tests with five skips. Ten native Windows tests passed, including CPU and OpenGL viewport checks and the compact window regression. Ruff, mypy and the Poetry lock check passed.
- **Verified** All 81 packaged application modules matched the workspace probe. Both themes at 100% and 150% simulated scale reproduced the source samples on M17. The original hashes matched and the copied CLI validated the project. [Audit measurements](docs/desktop-ui-audit.md#some-control-states-are-difficult-to-distinguish)
- **Next** Review text scaling and access to key panel columns in narrow layouts. The Windows Narrator walkthrough remains open. [Q-036](questions_open_topics.md#q-036---desktop-keyboard-access-and-compact-layout)

### 2026-11-27 - Desktop accessibility - Scaled text and prioritized panel status

- **Changed** Set a 12 pt body text floor and scaled section headings and the job percentage from the body font. Moved Solve result next to WCS, sized columns and rows for the font, and kept one complete panel row in a populated table. The panel heading moves above the controls when the row is too narrow. [Desktop guide](docs/guide.md#run-the-desktop-app)
- **Checked** On M17 the first six Overview columns fit at 630 × 650 logical px with 12 pt text and at 800 × 650 with 14 pt text and 150% simulated Qt scaling. The Command Panel, preview and crop controls remained available. The wide view displayed all nine columns. [Typography measurements](docs/desktop-ui-audit.md#desktop-readability-falls-below-the-skills-body-text-guideline)
- **Next** Verify the local beta 26 Windows bundle. [Windows build procedure](docs/windows-release.md#build-portable-windows-packages)

### 2026-11-27 - Windows handoff - Verified beta 26 desktop typography

- **Built** Both launchers came from clean commit `c3dac70246c36f3e1ca9f8e39cde9621c3779fd2` using `poetry.lock`. The desktop title and CLI report `0.1.0b26`. Both launchers match their recorded SHA-256 checksums. [Windows verification](docs/windows-release.md#verification-status)
- **Source checks** The desktop offscreen suite passed 55 tests with five skips. Three focused native tests passed at 150% simulated scaling. Ruff, mypy and the Poetry lock check passed.
- **Verified** The copied desktop matched the source on the M17 project in both themes and with CPU and OpenGL at the larger text size. Six key columns and a full row fit in both compact layouts. Arrow navigation, preview building and crop editing passed. All nine Overview columns fit in the wide layout. Input hashes matched and the copied CLI validated M17. [Audit measurements](docs/desktop-ui-audit.md#desktop-readability-falls-below-the-skills-body-text-guideline)
- **Next** Review locale-aware decimal input. The Windows Narrator walkthrough remains open. [Q-036](questions_open_topics.md#q-036---desktop-keyboard-access-and-compact-layout)

### 2026-11-27 - Desktop accessibility - Localized decimals and clarified empty previews

- **Changed** Desktop decimal fields and numeric table edits use the Qt locale for entry and display. The preview explains what to do when there is no image and emphasizes Add Panels, Build Preview or Export as the workflow advances. [Desktop guide](docs/guide.md#run-the-desktop-app)
- **Checked** English and Turkish settings and panel edits round-tripped exact values. Grouping separators and nonfinite inputs were rejected with a field-specific example. The desktop suite passed 58 tests with five skips.
- **Next** Record the Windows bundle results and complete the Narrator walkthrough. [Q-036](questions_open_topics.md#q-036---desktop-keyboard-access-and-compact-layout)

### 2026-11-27 - Windows handoff - Verified beta 27 desktop audit workflows

- **Built** Both launchers came from clean commit `5b49ea6cde2ff8f0a6ff38ebff761811f2feb193` using `poetry.lock`. The desktop title and CLI report `0.1.0b27`, and both launchers match their SHA-256 records. Ruff, mypy and the Poetry lock check passed. [Windows verification](docs/windows-release.md#verification-status)
- **Verified** All 82 packaged application modules matched the source probe. M17 verified Turkish and English entry, exact numeric JSON on save, and the Add Panels, Build Preview and Export progression in both themes and with CPU and OpenGL. Input hashes matched, and the bundled CLI validated M17.
- **Closed** Windows Narrator on the beta 27 launcher spoke Add Panels, the M17 table selection, Auto Frame, Mosaic preview, the WCS and FITS attachments, both ICC rows and Pixel scale. It spoke the focused controls in both directions through Plate Solve Settings. The three settings dialogs closed with Escape. Q-036 is resolved. [Narrator walkthrough](docs/desktop-ui-audit.md#windows-narrator-walkthrough)

### 2026-11-27 - Desktop workspace - Adopted a 1920 × 1080 reference display

- **Changed** The desktop opens maximized. The panel table and preview share a horizontal splitter when both fit, and stack in smaller windows. Each orientation retains its own divider adjustment during the session. [Desktop guide](docs/guide.md#run-the-desktop-app)
- **Checked** Native Windows source runs opened M17, built its preview and entered crop editing in a 1920 × 1032 outer window. At simulated 100%, 125% and 150% scale, the preview measured 880 × 594, 875 × 485 and 868 × 366 physical pixels. The Command Panel stayed accessible. Restoring a compact window stacked the table above the preview.
- **Packaged** The beta 28 production launcher reproduced the source preview dimensions at all three scales on the available 2560 × 1440 monitor. CPU and OpenGL passed the wide-to-compact transition. The offscreen suite passed 282 tests with nine skips. Ruff, scoped mypy, lock validation, both launcher checksums, M17 input checksums and bundled CLI project validation passed. [Windows verification](docs/windows-release.md#verification-status)

### 2026-11-27 - Phase 10 - Planned the desktop workspace and preview workflow

- **Added** Defined stages 10A–10H for the Full HD baseline, Command Panel and preview focus, workspace restore and project intake, table and solve review, preview and crop, sky panel outlines, export review, and Windows acceptance. [Phase plan](docs/phase-10.md)
- **Checked** Reviewed the eight acceptance gates against the existing workspace, history, preview and export contracts. Verified the local Markdown links and anchors.
- **Next** Record the beta 28 layout, keyboard and responsiveness baseline in 10A. Measure sky panel outline accuracy and resource limits before 10F. [Q-037](questions_open_topics.md#q-037---sky-panel-outline-accuracy-and-resource-bounds)

### 2026-11-27 - Phase 10 - Planned left navigation and dedicated views

- **Changed** Defined a vertical left menu for Panels and Preview with shared job controls. Updated workspace restore and linked panel selection for the two-view layout. [Workspace layout](docs/phase-10.md#workspace-layout)
- **Checked** Reviewed the layout and acceptance gates for compact windows, keyboard switching, selection and crop continuity, and active jobs. Verified the Markdown links.
- **Next** Measure beta 28 in 10A, then deliver the two views and shared controls in 10B. [Navigation acceptance](docs/phase-10.md#10b-left-navigation-and-dedicated-views)

### 2026-11-27 - Plate solve - Diagnosed missing-mask reporting

- **Checked** Beta 28 CLI and the offscreen desktop reproduced the same mask prerequisite on two real terrain panels. The main status showed two failures and the per-panel outcomes carried the reason with zero solver attempts.
- **Checked** A temporary copy with conservative sky masks reached Gaia on both panels. Both blind searches reached the 30-second attempt cap with the current local settings. The project and source image hashes matched after testing.
- **Next** Track the missing actionable message in [Q-038](questions_open_topics.md#q-038---plate-solve-summary-omits-the-missing-sky-mask).

### 2026-11-27 - Phase 10A - Measured the desktop reference layouts

- **Recorded** Captured the beta 28 empty, busy, M17, crop and scrolled PA4 states on native Windows. Checked Full HD at 100% and simulated 125% and 150%, plus the two compact sizes. On M17, hiding the command dock recovered 195 logical px of preview height at 100%.
- **Checked** CPU and OpenGL input feedback, bidirectional Tab order, keyboard cancellation, adaptive preview job counts and `Ctrl+Shift+F` in the table, crop and command entry. Froze response and outline gates using M17, the real PA4 SIP pair and the controlled SKY-07 case. The beta 28 portable CPU replay passed at simulated 125%. Seven focused tests, Ruff and local documentation links passed. [10A evidence and rerun commands](docs/phase-10a-baseline.md)
- **Next** Implement the dedicated views and shared workspace controls in [10B](docs/phase-10.md#10b-left-navigation-and-dedicated-views).

### 2026-11-27 - Phase 10B - Implemented the desktop workspace in source

- **Changed** Mounted dedicated Panels and Preview views with shared project and job state. Added the collapsible Command Panel, shared cancellation for desktop and command workers, and `Ctrl+Shift+F` preview focus mode. Adaptive size refreshes reuse the resolved grid and keep the current preview visible.
- **Prepared** Updated regression cases for view navigation, compact layouts, crop and preview continuity, and shared command cancellation. Updated the desktop guide and portable checker for the new controls.
- **Next** Run the source tests and native 10B acceptance and response measurements, then build and verify the next Windows beta. The owner requested verification after implementation. [10B acceptance](docs/phase-10.md#10b-left-navigation-and-dedicated-views)

### 2026-11-27 - Phase 10B - Verified the workspace and beta 29

- **Checked** Native M17 and PA4 passed view and crop continuity, row and scroll restoration, cancellation, compact layout, and response targets. Full HD recovered 195 logical px and focus mode used 93.49% of the workspace width. Five rapid resizes coalesced into one preview job.
- **Verified** The source suite passed 283 tests with nine skips. Nine focused tests passed on the final beta 29 source, with Ruff, scoped mypy and lock checks. Built from clean commit `25d8d85711d4c6176722a6c2ef8de0f916f0d766`. Both versioned launchers match their build records. The copied desktop verified Windows accessibility selection, M17 crop continuity and focus mode. The copied console validated M17. [Phase results](docs/phase-10.md#10b-native-source-measurements) · [Build verification](docs/windows-release.md#verification-status)
- **Next** Implement workspace restore, recent projects and file drop in [10C](docs/phase-10.md#10c-workspace-restore-and-project-start).

### 2026-11-28 - Phase 10C - Verified workspace restore and beta 30

- **Changed** Added screen-relative workspace preferences, Reset Workspace, recent projects and cancellable panel drop preflight. Image batches use the existing Add Panels history action. Project drops use the existing unsaved-project choice.
- **Checked** Native Windows source verified floating dock recovery, reset, cancelled close and recent-project edge cases. Native Qt drop events exercised M17 and a single Undo restored the empty session. The M17 source hashes matched. The full suite passed 285 tests with nine skips. Ruff, scoped mypy and the Poetry lock check passed.
- **Verified** Both beta 30 launchers were built from clean commit `e9185349e882c566243c5f14c252301248baa81f` and match their SHA-256 records. The copied desktop restored its bounds and dock, opened M17 from Recent Projects and opened schema v1. The copied CLI validated M17. [10C evidence](docs/phase-10.md#10c-local-windows-results) · [Windows build](docs/windows-release.md#verification-status)
- **Next** Implement panel filtering and actionable plate solve feedback in [10D](docs/phase-10.md#10d-panel-table-and-plate-solve-summary).

### 2026-11-28 - Phase 10D–10G - Implemented panel, preview and export controls

- **10D** Added combined filename, sky-band and WCS filters, stable source selection, a pinned first column and a Plate Solve summary with actionable mask feedback.
- **10E** Added device-pixel zoom, a centered 1:1 action and feedback for visible native samples while retaining crop editing and the existing detail limits.
- **10F** Projected detector edges from the prepared WCS, fitted shift and output crop. The viewport draws and selects the same outlines on CPU and OpenGL.
- **10G** Added a cancellable export preflight and a review of the effective grid, dimensions, intent, format, coverage and photo settings before the save dialog.
- **Next** Run the Windows matrix and verify the copied beta through [10H](docs/phase-10.md#10h-windows-acceptance-and-handoff).

### 2026-11-28 - Phase 10H - Verified local Windows beta 31

- **Checked** The source suite passed 291 tests with nine skips. Fourteen native viewport, GPU and workspace cases passed, including simulated OpenGL fallback. The Full HD and compact replays passed on the second display at the recorded scales. The owner removed Narrator speech verification from this phase. Keyboard and Windows UI Automation checks remained in scope.
- **Checked** The unmasked Test1 observation panels reported the sky-mask requirement. Real M13 ASTAP D05 solved and both early and partial cancellation behaved as reported. M17, SKY-07 and PA4 met the outline accuracy and resource targets. The M17, PA4 and Paranal desktop exports matched independently reopened source and portable CLI outputs. The source hashes matched.
- **Verified** Both copied beta 31 launchers match the SHA-256 values and clean source commit `6eca1d4a1bcf0ff11158c88f9a1ed313ee1bd08b` in their build records. The desktop passed the M17 workflow across both themes and three scales. The console version and M17 validation passed. [Phase 10 evidence](docs/phase-10.md#10h-local-windows-results) · [Build verification](docs/windows-release.md#verification-status)
- **Next** Retain the clean-machine and redistribution gates for public distribution. [Distribution tracking](questions_open_topics.md#q-005---application-licensing-and-distribution-model)

### 2026-11-28 - Confirmed Windows Narrator scope

- **Checked** The desktop source and packaging contain no Narrator startup, integration or toggle. Narrator was not running in the Windows session. The project plan records its exclusion from feature and acceptance scope and retains Qt keyboard access and UI labels. No application rebuild was needed. [Phase 10H scope](docs/phase-10.md#10h-windows-acceptance-and-handoff)

### 2026-11-28 - Measured desktop density at 100% Windows scaling

- **Checked** The beta 31 portable runtime and source both reported 96 DPI and matching control heights. On the secondary monitor, the 12 pt body style measured 21 px line height versus 16 px for the Windows 9 pt font. Restoring the system font in an isolated source probe reduced the Plate Solve button from 31 to 26 px. Altering only vertical button padding reduced it to 27 px. The table's separate 32 px row minimum remained in both experiments.
- **Next** Record the density decision under [Q-039](questions_open_topics.md#q-039---desktop-density-at-100-windows-scaling). The investigation left the installed package and source behavior unchanged.

### 2026-11-28 - Restored system text and compact desktop controls

- **Changed** Removed the 12 pt application font floor, reduced button and left navigation padding, and lowered the panel row minimum to 26 px with font-aware growth. Updated the existing Panel table regression to cover 9 pt and 14 pt system fonts. [Density issue](questions_open_topics.md#q-039---desktop-density-at-100-windows-scaling)
- **Checked** On the secondary monitor at 100%, the source used 9 pt and measured 24 px for Plate Solve and 26 px for panel rows. Rows grew to 34 px with a simulated 14 pt system font. The compact M17 and PA4 workflows passed at 630 × 650 standard and 800 × 650 with enlarged text at simulated 150%. There were 23 passing offscreen checks and 14 passing native checks at each of 100% and simulated 150%. Ruff, scoped mypy and `poetry check --lock` passed.
- **Verified** The copied desktop measured 24 px for Plate Solve, the filename filter and the Panels menu row at 100%. M17 preview, outline navigation, actual size and export review cancellation passed on the copied desktop. Both beta 32 launchers match their build records and source commit. [Windows verification](docs/windows-release.md#verification-status)

### 2026-11-28 - Desktop launch - Corrected the shortcut to the panel table

- **Diagnosed** The Windows desktop shortcut opened the unversioned build output. Its older executable exposed **Project panels** as a list. The versioned beta 32 executable opened the M17 project and exposed **Panel control table** as a table with two rows.
- **Verified** Retargeted the shortcut and its working directory to the versioned beta 32 package. Launching the saved shortcut opened the expected executable and showed `0.1.0b32 (Beta)` in its title. The launcher checksum matched the build record. All ten focused source tests passed. [Shortcut finding](questions_open_topics.md#q-040---desktop-shortcut-opens-the-legacy-panel-list)
- **Next** Check the shortcut target against the verified versioned package at future local handoffs. [Portable build workflow](docs/windows-release.md#build-portable-windows-packages)

### 2026-11-28 - Workspace cleanup - Retained the latest five local branches and betas

- **Changed** Removed 16 merged local branch references and 28 old worktree registrations. Moved nine older package folders and 28 versioned build folders to the sibling `AstroMosaic_v1-cleanup-2026-11-28` archive with a restoration manifest. Preserved the alternate beta 25 commit under `refs/archive/windows-builds/beta25-original`.
- **Checked** Kept the five local branches by tip commit date, the five beta 28–32 desktop and CLI pairs, and the beta 32 shortcut target. The ten launcher checksums matched their build records. Git tags and pending project edits were preserved. [Windows verification](docs/windows-release.md#verification-status)

### 2026-11-28 - Phase 10 review and local beta 33 verification

- **Changed** Charged optional detector outlines against the memory remaining after the preview raster, reused desktop calibration guidance in export review, and corrected zooming out after 1:1 on small previews. Published the Phase 10 evidence and its outline measurement script with the application changes.
- **Checked** All three regressions failed before the fixes and passed afterward. The offscreen suite passed 292 tests with 11 skips. Native Windows passed 19 tests and two additional CPU and OpenGL zoom cases at simulated 150%. Ruff, scoped mypy, the Poetry lock check, and the M17, PA4 and SKY-07 outline baseline replays passed.
- **Verified** Built the desktop and CLI from clean commit `ec1bac7f97b30db82ca2205cc0287316884dc884`. The portable M17 replay retained the raster under the outline limit and reduced its visible width from 69 to 57 px after 1:1. The copied desktop showed the calibration guidance and the CLI validated both panels. Updated the local shortcut to beta 33. [Windows build record](docs/windows-release.md#verification-status)
- **Next** Track slow project storage and early export size checks in [Q-041](questions_open_topics.md#q-041---slow-project-storage-can-block-desktop-input) and [Q-042](questions_open_topics.md#q-042---export-review-checks-the-output-byte-limit-after-confirmation).

### 2026-11-28 - Sky mask editor and automatic Test1 horizon recovery

- **Changed** Expanded the mask editor, added a pointer-tracked brush outline, made foreground the complement of an applied sky selection, and added mask status and row actions in Panels. Automatic detection uses per-column contrast and searches closer to the image bottom.
- **Checked** The focused source tests passed. Both real Test1 panels now suggest mixed content and recover 98.0% and 100.0% of the saved reference sky. [Mask replay](docs/phase-3d.md#beta-34-sky-mask-replay)
- **Next** Verify the clean beta 34 package on Windows and retain difficult-horizon follow-up in [Q-043](questions_open_topics.md#q-043---automatic-sky-masks-on-complex-terrain).

### 2026-11-28 - Windows handoff - Verified beta 34 sky masking

- **Verified** The copied desktop opened the automatic editor from each Test1 row on the secondary monitor, showed the brush outline, and applied, saved and reopened both masks. Their labels matched the source replay. The copied console validated both M17 panels. Launcher versions and hashes matched their build records. Updated the desktop shortcut. [Windows build records](docs/windows-release.md#verification-status)
- **Next** Review automatic proposals on complex terrain and retain manual correction for weak or misleading boundaries. [Q-043](questions_open_topics.md#q-043---automatic-sky-masks-on-complex-terrain)

### 2026-11-28 - Preserve foreground-only panels in the sky editor

- **Changed** Retained the ability to save an authored selection with no sky and gave that operation the explicit label **Apply as Foreground Only**. A blank draft still requires an edit before applying.
- **Checked** Verified ground-only selections and that an unchanged apply preserves the original FITS attachment. The full source suite passed 293 tests with 11 skips. The native Windows mask-history test, Ruff, scoped mypy, and the Poetry lock check passed.
- **Verified** The copied beta 35 desktop opened and saved both Test1 masks, showed the brush outline, and saved a foreground-only second panel. Both launcher hashes match the build records for clean source commit `c732680444cd19961a15497876e040086b5672da`. The copied CLI validated the M17 pair. The Windows shortcut points to the verified beta 35 launcher. [Windows build records](docs/windows-release.md#verification-status)

### 2026-11-28 - Diagnose Test1 plate solving with the saved masks

- **Checked** Replayed both saved panels through the source solve job with the current desktop settings. ASTAP D20 and Seiza/Gaia timed out during blind search on both panels. Verified every staged FITS sample, the complementary fill, and the unchanged project and TIFF checksums.
- **Changed** Documented the solve input and the measured failure stages. Recorded the unresolved hinted recovery in [Q-044](questions_open_topics.md#q-044---test1-masked-panels-time-out-in-blind-search). [Replay summary](docs/phase-3d.md#test1-plate-solve-input)

### 2026-11-28 - Test the nominal Nikon scale on the saved Test1 masks

- **Checked** Verified the missing focal-plane pitch and tested a 5.94 µm override in a project copy. ASTAP received a 39.62° height hint. Panel 1 produced a candidate with 185 matches and insufficient strict edge support. Panel 2 produced no hinted candidate. Project and TIFF checksums matched.
- **Next** Retain the result and verify recovery with an independently established effective scale and pointing when available. [Optical hint trial](docs/phase-3d.md#test1-optical-hint-trial)

### 2026-11-28 - Bundled camera pitch and single-field optical edits

- **Changed** Added an offline lookup from manufacturer camera specifications. TIFF, FITS and XISF inspection share the catalog fallback with plate solving. The panel table and settings offer one editable pixel-size field and display the inherited value or a legacy pair. [Camera catalog sources](docs/camera-pixel-sizes.md)
- **Checked** The focused source tests verified metadata precedence, TIFF resampling guards, table edits, reset, and saved overrides. Next verify the copyable beta 36 Windows package on the two owner Test1 panels.
- **Verified** The full source suite passed 294 tests with 11 skips. The four native table tests, scoped source mypy, Ruff, and the Poetry lock check passed. The copied Windows desktop on the secondary display read both Test1 pitches, saved and reopened a 6 µm manual edit, and restored 5.94 µm after clearing it. The copied CLI inspected both raw inputs at 5.94 µm and 24.504 arcsec/pixel. Launcher versions and hashes match their records. The desktop shortcut points to beta 36. [Windows build records](docs/windows-release.md#verification-status)

### 2026-11-28 - Compare Test1 edge-support recovery paths

- **Checked** The first panel repeated a 185-match TAN under the standard policy with 1.684 px held-out P95 and two supported outer sectors. Local Gaia received the TAN center and catalog scale as hints and returned no qualified candidate. The scoped controls used temporary sidecars and the current source images.
- **Next** Compare an independently solved reference or regional sky matches and preserve strict held-out verification for qualified geometry. [Test1 controls](docs/phase-3d.md#test1-edge-support-controls)

### 2026-11-28 - Solve Test1 panel 1 in nine native tiles

- **Checked** Verified all masked samples across the disjoint crops. Independent local searches solved the center with SIP-3 and passed its edge checks. Refit from the full-panel TAN passed the same checks for three tiles. The source and project checksums matched. [Nine-tile results](docs/phase-3d.md#test1-panel-1-nine-tile-solve)
- **Next** Track the remaining association and held-out failures before attempting a whole-panel fit from regional evidence. [Test1 recovery](questions_open_topics.md#q-044---test1-masked-panels-time-out-in-blind-search)

### 2026-11-28 - Plan Phase 11 wide-angle sky solving and merge

- **Changed** Added the Test1 acceptance phase, the proposed per-panel WCS and mosaic warp decision, and shared terminology. The five stages cover the frozen inputs, overlapping solves, one WCS per panel, independent overlap and export checks, and a verified Windows workflow.
- **Checked** Reviewed the staged plan against the nine-tile evidence, solve gates and current persistence and renderer contracts. Reviewed Markdown links and anchors.
- **Next** Start with Phase 11A and freeze Test1, its intended sky footprint and independent audit samples. [Phase 11 plan](docs/phase-11.md)

### 2026-11-28 - Document mosaic render performance findings

- **Changed** Added [core_base_update.md](docs/core_base_update.md) summarizing the observed bottlenecks in `render_mosaic`, `TileSky`, and `resampling.sample`, comparing them with AstroPixel Processor's multi-core architecture and Seti Astro Suite Pro's acceleration techniques (`setiastrosuitepro-main`), and outlining prioritized optimization steps.
- **Checked** Reviewed referenced source paths, line ranges, and Markdown links against both codebases.
- **Next** Profile a representative mosaic render and prioritize tile/budget sizing, multi-core tile execution, and sparse-grid/direct WCS optimization.

### 2026-11-28 - Diagnosed merged-mosaic render latency

- **Checked** Measured the saved M31 two-panel merge (2376 × 2381, linear FITS): preview 1.31 s and export 3.68 s. Measured an 8917 × 10259 two-panel sRGB TIFF project: preview 16.3 s at a 512-edge overview and 34.0 s at 1024, while a 512 × 512 full-resolution detail took 0.5–1.0 s. The 25% overview spent about 6.0 s in sRGB decode, 3.9 s in TIFF window reads, 1.9 s in WCS mapping and 0.9 s in sampling.
- **Located** The renderer keeps no merged raster; each preview and export reopens the originals and samples the project grid. A 128 × 128 tile on the rotated, disconnected TIFF pair read a 1243 × 2093 source window and split 86 times. Saved project sky masks use the CPU tile reader, so the GPU preview path is unavailable. Test1's 16-bit RGB TIFFs also carry EXIF sRGB, which forces the photo path for visual rendering.
- **Next** Profile the owner's actual merged project and choose among fewer WCS round-trips, tighter rotated-panel windows, batched TIFF reads and a bounded preview cache. [Q-035](questions_open_topics.md#q-035---desktop-panel-import-and-sky-preview-latency)

### 2026-11-28 - Plan nightscape mosaic reorientation

- **Changed** Rewrote [core_base_update.md](docs/core_base_update.md) as the reorientation plan toward fast, PTGui-quality nightscape mosaics. It records the owner decisions: nightscape first, scientific mode in the background, and multi-anchor placement that solves every panel and anchors each to the catalog from its predicted pose. The plan adds a shared lens model with per-panel rotations, a global bundle adjustment, a decode cache and parallel warp-map renderer, multiband seams with vignetting and gradient matching, and stages R0–R7. The render performance findings moved to its appendix. Opened [Q-045](questions_open_topics.md#q-045---nightscape-reorientation-inputs-and-targets).
- **Checked** Reviewed the plan against the architecture plan, Phase 11, ADR-0033, the current renderer and registration code, and Seti Astro Suite Pro's Mosaic Master. Reviewed Markdown links and anchors. No application tests apply to this documentation change.
- **Next** Start R0: ADR-0034, architecture plan revision 4.0, the regression set with the owner's multi-panel nightscape and baseline metrics on the current build.

### 2026-11-28 - Add the panaroma1 nightscape set to the plan

- **Changed** Added the owner's 23-panel `panaroma1` NEF set to the regression set and the R1–R6 gates. Moved camera RAW import into R1 with `rawpy`, and recorded the R0 baseline route through isolated RAW development to TIFF. Updated Q-045 and Q-009. [Regression set](docs/core_base_update.md#10-validation-approach)
- **Checked** Read the EXIF of all 23 files: Nikon D5300, 24 mm, f/4, 10 s, ISO 6400, captured 2024-11-02 over 18 minutes. Each holds a 6016 × 4016 sensor image and embedded previews. A contact sheet of the previews shows three rows: horizon with lit trees, middle with a partial tree line, and an almost sky-only upper row. The files are ignored by Git. GPS tags exist and were not recorded.
- **Next** Start R0 with the file hashes, the hardware record and baseline metrics.

### 2026-11-28 - Prepare the Claude Code development environment

- **Changed** Added `CLAUDE.md` (imports AGENTS.md, records the venv, tool and second-monitor rules), `.claude/settings.json` (tool allow list, deny rules for source images and data), three hooks in `.claude/hooks/` (ruff format and lint after Python edits, block writes to original data and output, remind to update this file when code changed), the `windows-beta-handoff` skill, and `.mcp.json` with the Context7 library-documentation server. Installed Poetry 2.5.2 in `%USERPROFILE%\.poetry-venv` and added its `Scripts` folder to the user PATH.
- **Checked** Settings and MCP JSON parse. The data guard blocks a `.tif` path and allows `.py`. The ruff hook passes a clean Python file and fails on a missing one. The stop hook passes with the log already modified. `poetry check --lock` passes. Not checked: hooks firing inside a live Claude Code session, and Context7 server start (needs approval of `.mcp.json` on first use).
- **Next** Restart Claude Code in this folder, approve the project MCP server, and confirm the hooks run on a real edit.

### 2026-11-28 - Develop panaroma1 for the R0 baseline

- **Changed** Added [prepare_owner_nef_baseline.py](tools/prepare_owner_nef_baseline.py), which develops an owner NEF folder outside the application with isolated RawPy. It reuses the public nightscape conversion, now factored into `develop_series` in [prepare_nightscape_test_panels.py](tools/prepare_nightscape_test_panels.py): AHD, one daylight white balance and white level per set, linear sRGB, no gamma or auto-brightening, detector orientation. Panel records now include the LibRaw `raw_flip`. GPS is not read. Added [test_owner_nef_baseline.py](tests/integration/test_owner_nef_baseline.py).
- **Checked** The three new tests and the public data tests pass with `python -m pytest`. Ruff passes. The run with RawPy 0.28.0 from `.tooling/phase8d-wide-angle` developed all 23 `panaroma1` NEFs to 6016 × 4016 RGB UInt16 TIFFs in `output/r0-baseline-panaroma1/linear/` in 45 s, with source and output SHA-256 in `preparation.json`, and confirmed the originals unchanged. Not checked: the report contents and the TIFFs in the current build (this session cannot read `output/`).
- **Next** Load the derivatives into the current build with the `linear-srgb` profile and record baseline timings, memory and merge result.

### 2026-11-29 - Record R0 baseline metrics on the current build

- **Changed** Ran the current source build (0.1.0b36 code, CLI) on the regression set with local Gaia DR3 and ASTAP, a scale hint only, no sky masks and the 120 s panel budget. Hardware: Intel Core i5-14600K (14 cores, 20 threads), 63.7 GiB RAM, NVIDIA RTX 4070, NVMe SSD. Runner scripts are in the ignored `.tooling/r0-baseline/`; results in `output/r0-baseline-metrics/`.
- **Checked** `panaroma1` (33.7″/px hint): 10 of 23 panels solved (DSC_4033, 4035, 4038, 4039, 4047, 4052, 4054, 4055, 4057, 4062) in 11–49 s each; 8 timed out in blind search and 5 were rejected at held-out P95 2.9–3.5 px. Solving all 23 took 1,115 s, peak 119–206 MiB per process. The 10 solved panels framed to a 16995 × 18323 ZEA grid at 34.3″/px. Export fails with defaults: the 2 GiB output limit and missing BUNIT. With an 8 GiB limit and `--assume-surface-brightness` it rendered in 492 s on the CPU (19,152 tiles, 155.8 M covered pixels, peak 104 MiB). Test1: Panel 1 solved (ASTAP hinted, 185 matches, edges insufficient); Panel 2 failed; 91 s; no merge possible. Public Dead Tree 20 mm: 0 of 4 solved (all timed out). Milky Way Tree 35 mm: 0 of 3 (one rejected at 5.17 px P95, two timed out). No fisheye set and no located M31 control project, so those rows have no baseline. The merged image was not visually reviewed.
- **Next** Owner review of the baseline and the Section 2.2 targets. Then R1 (render core) and R2 (panel graph).

### 2026-11-29 - Complete the R0 reorientation records

- **Changed** Added [ADR-0034](docs/adr/0034-nightscape-product-reorientation.md). Revised the [architecture plan](astro_mosaic_python_first_architecture_en.md) to 4.0: header, executive decision, first slice, invariants, infrastructure rows (visual blend, sky geometry, resampling, camera RAW, scheduling), Sections 6.3, 6.5, 6.6, 7, 10 (R0–R7 milestones, Phase 8D–8F frozen, Phase 11 superseded) and 11; conflicting 3.12 text is marked historical. Updated the plan reference in AGENTS.md. Marked ADR-0033 and Phase 11 superseded and Phase 8D frozen. Re-scoped Q-016, Q-035 and Q-044, set the Q-029 revisit trigger to owner request, and updated Q-045 and the phase table. Added the [regression set](docs/regression-set.md), [`tools/regression_manifest.py`](tools/regression_manifest.py), its test and `tests/fixtures/regression_set.json` with 33 file hashes (Test1 3, `panaroma1` 23, public 20 mm 4, public 35 mm 3).
- **Checked** `regression_manifest check` passes. The new manifest and NEF tool tests pass with `python -m pytest`; ruff passes. All links in the new and edited sections resolve; the 134 broken links found are older references to local `output/phase8d-*` folders that are not present.
- **Next** Owner confirms or adjusts the Section 2.2 targets and reviews the baseline mosaic. Locate or recreate the M31 control and add a fisheye set when available. Then start R1 and R2.

### 2026-11-29 - Record the owner rule: no placement without a catalog solve

- **Changed** The owner ruled that no panel is placed without a verified catalog solve; a pose predicted from the panel graph is only a hint. Added decision 8 to [ADR-0034](docs/adr/0034-nightscape-product-reorientation.md). In the [reorientation plan](docs/core_base_update.md), updated the Section 2.2 sky placement and robustness targets, steps 3, 5 and 7 of Section 5.3, the Test1 regression row and the R3 acceptance (an unanchored run now places no panel). Updated the Test1 row in the [regression set](docs/regression-set.md) and Q-044.
- **Checked** Content review of the edited lines; documentation only.
- **Next** Owner confirms the remaining Section 2.2 targets; then R1 and R2.

### 2026-11-29 - Start R1 with the decode cache

- **Changed** The owner confirmed the Section 2.2 targets ([reorientation plan](docs/core_base_update.md#22-success-measures), Q-045) and started R1. Added [`io/decode_cache.py`](src/astromosaic/io/decode_cache.py): it decodes any `PanelSource` once, in bounded row strips, into float32 `.npy` memory maps with a separate validity mask and 2×, 4×, 8× and 16× area-averaged levels of valid samples. Entries are keyed by source path, fingerprint, dimensions and decoding settings, built in a temporary folder and published by rename after `entry.json`, so a cancelled or failed build leaves nothing that looks complete. Not yet used by the preview or export pipeline.
- **Checked** Four new tests in `tests/numerical/test_decode_cache.py` (level 0 equality with NaN positions, decode once, valid-only pyramid averaging with odd edges, key changes, cancellation cleanup on Windows); ruff and mypy pass. On Test1 `s50_p1.tif` (4040 × 6064 sRGB) the build took 3.7 s and 405 MiB; 20 random 512 px tiles read in 0.05 s from the cache against 0.26 s decoded directly, with identical values; the 16× level (253 × 379) reads in under 1 ms.
- **Next** R1 slices in order: camera RAW reader through `rawpy` into the cache; wire the cache and pyramid into preview and export with a project cache folder and disk bound; warp node grids with the 0.02 px parity check; `cv2.remap` sampling and float32 accumulators; 512/1024 tiles with a thread pool and ordered writer, scaled budgets and stage timers; GPU preview for masked panels; packaging check.

### 2026-11-29 - R1: wire the decode cache into photo preview and export

- **Changed** Photo panels (sRGB and ICC TIFF) now read through the per-user decode cache after the photo fit and refinement ([`pipeline/mosaic.py`](src/astromosaic/pipeline/mosaic.py)). The cache key adds a `decode_settings` string from `PhotoTileSource` (color method, profile hash, preset, sky mask fingerprint and mask provenance). Previews sample the coarsest pyramid level no wider than the local output sample spacing, so decimated previews are area-averaged instead of point-sampled; exports always read level 0. The cache folder is `%LOCALAPPDATA%\AstroMosaic\cache\decode` (override or `off` through `ASTROMOSAIC_DECODE_CACHE`), trimmed least recently used to 20 GiB. A cache write failure falls back to direct decoding. Tests use a session temporary cache through `tests/conftest.py`. Fixed the R0 NEF test typing and added `rawpy` to the mypy missing-import list.
- **Checked** Full suite: 275 passed, 40 skipped. New test: cached preview of one-pixel stripes equals the 2× area mean while the point-sampled preview aliases. The exact point-sampling preview test now runs with the cache off. Ruff passes; mypy reports only the 10 earlier errors in `test_phase10_workspace.py`, `test_panel_table.py` and `test_real_zea_mapping.py`. Saved `t2` project overview: 13.1 s → 1.8 s (512 edge) and 15.6 s → 3.8 s (1024 edge) warm, 7.8 s on the first, cache-building run; projects that already took about 2 s are unchanged. A two-panel 24 MP entry pair used 793 MiB on disk.
- **Next** Camera RAW reader through `rawpy` into the cache; then warp node grids with the 0.02 px parity check.

### 2026-11-29 - R1: defer camera RAW; sparse warp node grids

- **Changed** The owner deferred camera RAW import (`rawpy`) until the other R1 items are done, because they do not depend on it; recorded in the R1 scope and acceptance ([R1](docs/core_base_update.md#r1--fast-render-core)) and Q-009. New [`geometry/warp.py`](src/astromosaic/geometry/warp.py): `TileWarp` evaluates the exact output → panel mapping on a node grid every 16 raster pixels (plus one outer ring) and interpolates it with separable Catmull-Rom weights. A cell is interpolated only when its 16 support nodes map and the interpolated value is within 0.02 source px of the exact one at the cell center and two quarter points; the center alone misses the cubic error term t(1−t)(1−2t), which vanishes there. Other cells, including projection domain edges, are evaluated exactly. Nodes are anchored to the whole raster (to output pixels at unit scale), so preview windows and exports with different tilings interpolate from the same nodes; nodes and check points share one exact evaluation per tile and panel. Mosaic tiles (preview and export) use it; tiles too small for a grid keep exact evaluation. Node grids are not yet cached across tiles. `test_footprints.py` now counts one mapping per panel and tile on either path.
- **Checked** Full suite: 281 passed, 40 skipped; mypy reports only the 10 earlier errors. New `tests/numerical/test_warp.py` (6 tests): rotated 50 × 34° TAN-SIP field at TAN and ZEA output with a sample shift, a 60× reduced preview tile, a ZEA disk edge crossing the tile, the exact fallback path, and tiling invariance (identical coverage, coordinates within the 1e-8 px SIP inversion tolerance, which already depends on the batch on the exact path). The first version (center check only, tile-relative nodes) failed four existing parity tests: 0.05 px error on a strong cubic SIP, and preview/export sample differences. On the solved SIP-3 `dsfsf` panels (6000 × 4000, 33″/px), sampled 128 px tiles over a 9600 × 6400 output gave at most 0.00002 px difference, identical coverage, and 2.4 s → 0.45 s mapping time. Warm-cache previews, exact → grid: `t2` 1.63 → 0.54 s (512 edge) and 3.47 → 1.11 s (1024), `dsfsf` 1.90 → 0.75 s and 1.82 → 0.57 s; coverage identical, largest sample difference 1.8e-5. The desktop command panel test failed once in the full suite and passed alone and in the next full run.
- **Next** `cv2.remap` sampling with float32 accumulators and tight source windows; then 512/1024 tiles with a thread pool.

### 2026-11-29 - R1: OpenCV visual sampling and float32 accumulation

- **Changed** Added `opencv-python-headless` 4.14 (Apache-2.0). Photo (visual) panels sample through `resampling.sample_visual`: one bilinear `cv2.remap` call on a float32 stack of all channels plus the validity mask. Their weighted numerator accumulates in float32. Scientific panels, and windows or maps over OpenCV's 32767 px limit, keep the float64 `map_coordinates` reference. OpenCV rounds positions to 1/32 source px; recorded in [the rendering plan](docs/core_base_update.md#6-rendering-engine).
- **Checked** Synthetic 512² RGB tile: `cv2.remap` 7 ms against 33 ms for the reference; an exact NumPy float32 bilinear took 52 ms. New `tests/numerical/test_visual_sampling.py` (3 tests): mono and RGB values within the gradient bound for a 1/64 px shift, visual coverage contains the reference coverage and adds only points within 1/64 px of the grid, the tile stays unchanged, and the fallback matches the reference. Full suite: 284 passed, 40 skipped. Ruff passes; mypy reports only the 10 earlier errors. Warm-cache preview, reference → OpenCV: `t2` 0.68 → 0.70 s at a 512 edge and 1.62 → 1.34 s at 1024; `dsfsf` 0.93 → 0.63 s and 0.60 → 0.51 s. Coverage was identical. The largest value difference was 0.013 (99th-percentile level 0.10) at sharp stars; against the reference with positions snapped to 1/32 px it is 0.0014, so the difference is OpenCV's position rounding.
- **Next** 512/1024 tiles with a thread pool and ordered writer.

### 2026-11-29 - R1: OpenCV sampling limited to photo previews

- **Changed** Owner choice: OpenCV sampling and float32 accumulation apply only to photo-panel previews. Photo and scientific exports keep the float64 `map_coordinates` reference unchanged, because OpenCV's 1/32 px rounding shifts sharp star values by up to 0.013. Recorded in [the rendering plan](docs/core_base_update.md#6-rendering-engine).
- **Checked** New test: a photo preview calls the OpenCV sampler and a photo TIFF export does not. Full suite: 285 passed, 40 skipped; Ruff passes; mypy reports only the 10 earlier errors.
- **Next** 512/1024 tiles with a thread pool and ordered writer.

### 2026-11-29 - R1: parallel tiles, ordered writer, scaled budgets and stage timers

- **Changed** `_RasterPlan.tiles` renders tiles on a thread pool and yields them to the single writer in submission order, with at most one queued or running tile per worker and an equal share of the working budget each; cancellation is checked before every yielded tile and stops the remaining jobs. Tiles default to 512 px (1024 for exports when that keeps the worker count; small rasters drop to 128 px so each worker has a tile). Workers default to the usable CPUs up to 8 (`ASTROMOSAIC_RENDER_WORKERS` overrides). New `core/resources.py` sets the automatic working budget to 40% of RAM, at most 8 GiB. `RenderSpec.tile_size` and `max_working_bytes` are `None` for automatic; manifests keep storing the former defaults (128 px, 64 MiB) to mean automatic, so no schema change. A shared lock guards astropy WCS calls, and reads from file-backed sources are serialized per source; decode-cache memory maps are read concurrently. `RenderProfile` (workers, tile size, map/read/sample/blend/write seconds) is on `MosaicResult` and `PreviewFrame`, not in the CLI JSON. [Rendering plan](docs/core_base_update.md#6-rendering-engine)
- **Checked** New `tests/numerical/test_parallel_render.py` (7 tests): 4-worker export and 3-worker preview identical to one worker, cancelled parallel export publishes nothing and leaves no worker threads, ordered output under out-of-order completion with a bounded queue, worker errors surface, tiling and worker choice by budget, and automatic resources round-tripping through a manifest. Six existing tests needed a per-tile cancellation check and a one-worker setting for a non-thread-safe call counter. Without the WCS lock, parallel exports were slower and gave different pixels. Exports at 1024/512/128 px tiles were identical at 2048² and differed by one 16-bit LSB in one pixel at 4096²; preview pixels changed by at most 0.0045 at 0.02–0.3% of pixels, within the OpenCV position rounding. Warm-cache `t2`/`dsfsf` against the previous commit (128 px, 64 MiB, one worker): 4096² photo export 12.7 → 1.7 s and 11.6 → 1.7 s; preview at a 512 edge 0.54 → 0.28 s and 0.66 → 0.26 s, at 1024 1.40 → 0.42 s and 0.59 → 0.22 s. With one worker the new code exports in 6.2 and 5.9 s. 14 workers were slower than 8 because mapping is serialized by the GIL and the WCS lock. Full suite: 292 passed, 40 skipped. Ruff passes; mypy reports only the 10 earlier errors.
- **Next** Cross-tile warp node cache to shorten the serialized map stage; GPU preview for masked panels; packaging check.

### 2026-11-29 - R1: warp interpolation through weight matrices

- **Changed** `TileWarp.in_panel` interpolates the node grid with dense per-axis Catmull-Rom weight matrices (`rows @ nodes @ columns.T`) instead of gathered `einsum` calls. Unusable nodes are zeroed first so NaN does not spread through the product; every cell that depends on one still falls back to exact evaluation. Tiles no longer build the full output pixel grid unless they are evaluated exactly; the sky-band limit is computed from one row and one column. The cross-tile node cache is dropped: profiling showed exact WCS evaluation is about a third of the map stage after this change, and tiles share only about 2% of their evaluated points. [Rendering plan](docs/core_base_update.md#6-rendering-engine)
- **Checked** Warm-cache `t2`/`dsfsf` against eced690: 4096² photo exports and 1024-edge previews are bit-identical. One-worker 4096² `t2` export: map stage 2.29 → 1.19 s. Eight workers: 4096² export 1.76 → 1.41 s and 1.62 → 1.34 s; preview at a 1024 edge 0.43 → 0.39 s and 0.22 → 0.20 s; at 512 unchanged within noise. New `test_unmapped_nodes_do_not_spread_into_interpolated_cells` (a ZEA disk edge crossing a 256 px tile) fails without the node zeroing. Full suite: 293 passed, 40 skipped. Ruff passes; mypy reports only the 10 earlier errors.
- **Next** GPU preview for masked panels; packaging check (OpenCV, Q-005 notices).

### 2026-11-29 - Plan: PTGui-style GPU mosaic viewer (R4a)

- **Changed**
  - Measured the current GPU preview path before starting the masked-panel item, and found it slower than the CPU path. On one synthetic 512 × 512 three-channel tile the OpenGL 4.3 compute sampler took 43.7 ms, against 12.3 ms for `cv2.remap` and 33.9 ms for the float64 reference. It also forces previews onto one worker.
  - Added the design for a texture-based GPU mosaic viewer to the reorientation plan, as Section 6.1 (pyramid page residency within a VRAM budget, mask textures, node-grid geometry and later analytic camera-model geometry, four-tap sampling, per-panel accumulation passes, CPU fallback).
  - Split R4 into R4a (viewer on the legacy geometry, which can start after R1) and R4b (projections and live dragging of center and roll).
  - Moved the masked-panel GPU item from R1 to R4a, and corrected Appendix A.2, which said masked panels could not use the GPU.
  - Recorded PTGui's GPU editor in Appendix B and the architecture stage table.
  - Opened Q-046 for the owner decisions. [Viewer design](docs/core_base_update.md#61-gpu-mosaic-viewer)
- **Checked**
  - The native GPU parity test with `ASTROMOSAIC_TEST_OPENGL=1` passes on M17 and fails on the PA4 photo pair. The tone levels differ (0.0100474 vs 0.0100479) because CPU photo previews have used `cv2.remap` since the R1 sampling change; this is recorded in Q-046.
  - OpenGL probe on the owner workstation: RTX 4070, OpenGL 4.6, 32768 px textures, 32 fragment texture units, 12 GiB reported, NVX memory info and bindless and sparse texture extensions available.
  - Documentation-only change; no application tests were run for it.
- **Next** Owner decisions in Q-046, then the R1 packaging check (OpenCV, Q-005 notices).

### 2026-11-29 - Retired the GPU preview compute sampler

- **Changed**
  - On the owner's decision (Q-046), removed the OpenGL 4.3 compute sampler (`ui/preview_compute.py`) and its `PreviewInterpolator` hook in resampling, the pipeline and the project API.
  - Also removed the direct TIFF point reads (`PointSampleSource`, `read_sample_pixels`, the per-job memory map) and the one-worker preview restriction.
  - Previews now sample on the parallel CPU workers. The GPU Acceleration setting and `--cpu-preview` still choose the OpenGL or CPU display of the finished frame, and the completion message no longer names a sampling backend.
  - Recorded the decision in [ADR-0038](docs/adr/0038-retire-gpu-preview-compute-sampler.md), which supersedes ADR-0031, and updated the reorientation plan, Phase 3C and Q-035/Q-046.
- **Checked**
  - Deleted the native GPU/CPU sampling parity test and the `serial` tiling case. The GPU settings test now checks the display backend.
  - The native OpenGL settings and viewport tests (`ASTROMOSAIC_TEST_OPENGL=1`) passed 6 of 6.
  - Full suite: 293 passed, 38 skipped (the two skipped native parity cases are gone).
  - Ruff passes, and mypy reports only the 10 earlier errors.
- **Next** R1 packaging check (OpenCV, Q-005 notices), then the remaining Q-046 decisions for R4a.

### 2026-11-29 - R3: panel camera model and WCS pose seeding

- **Changed**
  - Started R3 with the part that does not need the R2 panel graph. New [`geometry/camera.py`](src/astromosaic/geometry/camera.py) implements the [Section 5.1 camera model](docs/core_base_update.md#51-camera-model). `LensIntrinsics` has the projection (rectilinear, equidistant, equisolid or stereographic), focal length in pixels, radial k₁–k₃ and principal-point offset. `PanelCamera` adds a camera-to-ICRS rotation vector and a parity flag for mirrored panels, such as rows stored bottom-up.
  - Mapping is vectorized float64 NumPy without `SkyCoord`. Pixel → sky uses a closed-form projection and a Newton inverse of the distortion, clamped to the increasing branch. Rays beyond the projection's field, or beyond the radius where distortion folds, are reported invalid.
  - `fit_rotation` (Kabsch) fits a rotation, or optionally a reflection, from ray/sky pairs. It is the shared primitive for anchor consistency and pose propagation. `camera_from_wcs` seeds a panel pose from a solved WCS and returns the fit residual over a pixel grid, which measures how well the lens model explains that solve.
  - Not yet used by the pipeline. Lens groups from EXIF, persistence and the placement steps follow.
- **Checked**
  - New `tests/numerical/test_camera_model.py` (20 tests). Round trips for all four projections, with and without parity, stay within 1e-7 px using strong distortion and a decentered axis. Each projection's radius matches its definition. Out-of-field and folded-distortion rays are rejected. The rotation fit recovers a known rotation to below 0.5″ with 2″ noise and detects a reflection. TAN WCS seeding reproduces the solution within 1e-6″ in both parities, and an equidistant model fitted to a rectilinear 67° × 44° solve leaves residuals above 1°.
  - On 1 MP with an equisolid lens, pixel → sky took 0.26 s and sky → pixel 0.09 s.
  - Full suite: 313 passed, 38 skipped. Ruff passes, and mypy reports only the 10 earlier errors. The suite needs `python -m pytest`, because `test_owner_nef_baseline.py` imports `tools`.
- **Next** R2 (star detection and the panel graph) has not started, and R3 steps 2–4 and the inter-panel bundle terms depend on it. R3 work that does not need R2: lens groups from EXIF and the camera catalog, catalog projection and matching per panel (step 5), and a catalog-only bundle adjustment of one lens group.

### 2026-11-29 - R2: star detection, asterism links and `align --links-only`

- **Changed**
  - Started R2 on the owner's request before continuing R3. New Qt-free package [`alignment/`](src/astromosaic/alignment).
  - [`features.py`](src/astromosaic/alignment/features.py) detects stars with SEP on the valid, sky-masked samples. It works in 1024 px tiles with a 32 px halo, keeps stars at least 3 px from invalid samples, rejects extended, elongated and truncated objects, and keeps up to 2,000 stars spread over an 8 × 8 grid. Each tile runs first at 3× the threshold and falls back to 5σ only when it finds too few stars, because SEP took 0.2–2 s per tile in dense Milky Way fields at 5σ. Detection also records 32 px coverage cells and the valid-sample count.
  - [`links.py`](src/astromosaic/alignment/links.py) matches a pair from the lens group's camera rays (R3 camera model).
    - Triangles of six nearest neighbors give side-ratio invariants with longest-side and handedness checks, and matched triangles vote for star pairs.
    - RANSAC tries up to 4,000 Kabsch rotations scored on repeated votes.
    - Mutual nearest neighbors are collected at radii of 25, 12, 6 and 3 px, growing to 2× at the corners. Focal scale and k1 are refined together with the rotation once at least 40 inliers are found.
    - A link is accepted when its inliers exceed the expected chance count + 6σ + 10. Reports include inliers, expected chance, residual P50/P95, overlap fraction and the share of the overlap inside the inlier hull.
  - [`graph.py`](src/astromosaic/alignment/graph.py) runs detection on every project sky panel with its saved mask and builds the lens from the panel optics. It matches every pair in a lens group (no solve or placement prior) and reports components and unlinked panels. New CLI command `astromosaic align PROJECT --links-only [--projection ...]` prints the JSON report. Without `--links-only` it stops, because placement arrives in R3.
- **Checked**
  - New `tests/numerical/test_panel_links.py` (7 tests).
    - Detection behind a sky mask recovers injected stars within 0.1 px P95 and spreads them across the field. It also counts valid samples exactly and stops on cancellation.
    - Two 90° rectilinear cameras 55° apart link with 653 inliers (more than 98% correct), with rotation error under 0.01°, k1 recovered within 0.01 and focal length within 1% from a 3% wrong seed.
    - A 170° pair and a different-sky control are rejected.
    - The CLI requires `--links-only`.
  - Test1 (real, saved masks): Panels 1–2 link with 439 inliers (4.6 expected by chance) over 26% of the sky. The inlier hull covers 75% of the overlap, with residual P95 of 3.0 px. Detection took 7.1 s and matching 0.2 s, meeting the ≥50 inliers, ≥60% spread and ≤10 s R2 targets. Before the two-threshold change, detection took 48 s.
  - The `dsfsf`, `t2`, `rdsw` and `sdsf` projects (all the same 6000 × 4000 pair) link with 515 inliers, P95 3.3 px and 87% spread. The fitted focal length matches the Gaia solves within 0.05%, but the relative rotation differs from the solve-derived one by 6.0′ (Q-047).
  - Full suite: 320 passed, 38 skipped. Ruff passes, and mypy reports only the 10 earlier errors.
  - Not checked:
    - `panaroma1`: its TIFFs are in `output/`, which this environment cannot read.
    - A real shuffled-pair control.
    - Detection through the decode cache: it reads the source directly for now.
    - The desktop graph view.
- **Next** Owner runs `align --links-only` on `panaroma1`. R2 remaining: decode-cache reads, pair candidates from EXIF order or solves for large sets, shuffled-pair control on real data, desktop graph display (read only). R3: catalog matching per panel and bundle adjustment.

### 2026-11-29 - R2: pair ordering, real false-link control and the Panel Links view

- **Changed**
  - Pair candidates: [`alignment/graph.py`](src/astromosaic/alignment/graph.py) tries pairs nearest in project order first (project order stands in for capture order; no capture time is stored). It composes accepted link rotations per component and skips pairs in one component whose predicted overlap is below 2%. `--all-pairs` turns the skip off. The report adds `skipped_pairs` and each link's rotation vector, and `component_poses` exposes the composed rotations for R3.
  - Decode cache: tried and dropped for detection. Test1 took 11.4 s with a cold cache, 5.9 s warm and 7.1 s direct, and an entry of its own would duplicate about 400 MiB per panel, because preview entries are keyed by photo color settings. SEP holds the GIL, so threads do not speed detection up.
  - `align --save-stars FOLDER` writes `panel-N.npz` star lists (positions, flux, coverage; no image samples). New [`tools/link_control.py`](tools/link_control.py) matches two star folders across projects after quarter turns, as a real false-link control.
  - Desktop: Tools → Panel Links… runs `PanelLinksJob` off the UI thread with per-panel progress and cancellation. [`ui/panel_links.py`](src/astromosaic/ui/panel_links.py) shows a summary (groups, unlinked and unmeasured panels), a layout of linked panels at their relative optical-axis directions with accepted links as edges, and a table of every tried pair. The view is read only.
- **Checked**
  - New tests:
    - Five synthetic 96° panels 50° apart link as one chain: 4 tried and 6 skipped, with the same accepted set as `--all-pairs` (10 tried) and no false links.
    - Star list save and load, plus the quarter-turn transform and coverage.
    - Offscreen dialog contents and layout, and the window action enable rule and background job.
  - Real control: Test1 and `dsfsf` star lists matched across projects give 64 pairs with 0 false links. The highest result reached 57% of its threshold (Q-047).
  - Test1 with the current code: 439 inliers, 75% spread, 7.3 s.
  - Full suite: 324 passed, 38 skipped, before the last test-typing fix (the two desktop tests passed again after it). Ruff passes, and mypy reports only the 10 earlier errors.
  - Not checked:
    - The Panel Links view in the real desktop app with real panels (offscreen tests only).
    - `panaroma1` (its derivatives are in `output/`).
    - A packaged build.
- **Next** Owner runs `align --links-only` on `panaroma1` and opens Tools → Panel Links on Test1. Then R3: catalog matching per panel and the bundle adjustment.

### 2026-11-29 - R2: `panaroma1` links, shared group lens and SEP overflow fix

- **Changed**
  - The owner removed the CLAUDE.md data-access rule and the project hooks (`.claude/settings.json` is now empty, which also removes the ruff and progression hooks). This session then ran `panaroma1` through the CLI from `output/r0-baseline-panaroma1/linear/`, using a temporary scratchpad project.
  - Fixed a crash on the first wide-angle set. SEP's deblender overflowed on unmasked ground blobs, so detection now runs without deblending (`deblend_nthresh=1`), and a tile that still exceeds SEP limits yields no detections instead of failing the panel.
  - [`link_panels`](src/astromosaic/alignment/graph.py) now runs two passes. Pass 1 lets strong pairs fit their own focal scale and k1. When a lens group has at least 3 links with at least 100 inliers, pass 2 re-matches every pair with the group's inlier-weighted median lens held fixed (`match_pair(fit_lens=False)`). The report adds `fitted_focal_px` and `fitted_k1`.
- **Checked**
  - `panaroma1` (23 × 6016 × 4016, no sky masks):
    - All 23 panels link into one component, with 72 accepted of 90 tried pairs and 163 skipped. Pass 1 alone left panel 2 unlinked.
    - The group lens is 6,122 → 5,964 px (33.9″/px), with k1 −0.067.
    - Loop closures against a maximum-inlier spanning tree: median 31′ → 9.5′, P95 66′, max 104′ (on 4–5, 48 inliers).
    - Detection took 83–135 s and matching 49 s.
  - Against the R0 baseline solves (10 panels), links between solved panels agree within 12–25′. The solves themselves fit the camera model at 590–1,530″ RMS, and panels 6 and 7 are solved far from their linked neighbors.
  - False-link control: `panaroma1` against Test1 gives 368 pairs with 0 false links (max 73% of threshold). `panaroma1` against `dsfsf` is not a control: they share sky, and the 114 links are true overlaps (Q-047).
  - Test1 still links (439 inliers, 75% spread). Detection took 13–17 s in this session for both `f171903` and the current code, against 7.1 s earlier, so the R2 time target depends on the host state (Q-047).
  - Full suite: 324 passed, 38 skipped, before the nthresh restore. Ruff passes, and mypy reports only the 10 earlier errors.
- **Next** R3: catalog matching per panel and the bundle adjustment, starting from the shared lens and composed rotations. Find out why the host slowed down before re-timing R2.

### 2026-11-29 - Plan: product first, catalog solve no longer required for placement

- **Changed**
  - The owner asked which plan conditions and methods still forced scientific work. The review found:
    - The anchor solve inherited precision gates from ADR-0017 (whole-field TAN-SIP, RMS, held-out and edge support). R0 solved 10 of 23 `panaroma1` panels, 0 of 4 at 20 mm and 0 of 3 at 35 mm, and it still accepted two wrong solves (panels 6 and 7).
    - The rule "no placement without a catalog solve" dropped panels that link well.
    - The per-panel catalog P95 ≤ 1 px target forced refraction, proper-motion and epoch modelling.
  - The owner withdrew that rule and accepted all proposals. They are recorded as [ADR-0034](docs/adr/0034-nightscape-product-reorientation.md) decision 9 (decision 8 marked withdrawn) and as decision 5 in the [reorientation plan](docs/core_base_update.md#23-owner-decisions-recorded-2026-11-28).
    - Placement: a verified star link to the placed network places a panel (*linked*). A component without an anchor is merged and exported in a relative frame (*unanchored*) without a sky WCS.
    - Anchors: a correctness check on a central crop of about 20°, without the ADR-0017 gates.
    - Catalog matches: low weight in the bundle adjustment. Matches below 15° altitude are left out when time and location are known. No refraction, proper-motion or aberration model in R3.
    - Targets: overlap P50/P95 0.35/0.8 → 0.5/1.0 px. The catalog residual is a P95 ≤ 3 px diagnostic above 15°, not a gate. Seam step 0.5% → 1%. R2 Test1 time 10 → 20 s. The R3 check against an independent solve of a rendered crop is dropped.
    - Renderer and sequence: camera-model warp maps move from R4b into R3, so aligned projects render without Astropy WCS. R4a starts after R3. Visual exports may switch to `cv2.remap` if they miss the export target.
  - Plan edits:
    - Sections 2.2–2.4, 3, 5.1 and 5.3–5.5, 6 (item 3) and 6.1 (item 2).
    - Section 9 badges, Section 10 Test1 row, and the Section 12 intro, R2, R3, R4a, R4b and R5.
    - Two new risks: a wrong link placing a *linked* panel, and lens calibration from central-crop anchors.
  - Also updated: the [architecture plan](astro_mosaic_python_first_architecture_en.md) (primary workflow, Section 6.3 note, R3/R4a rows), the [regression set](docs/regression-set.md) Test1 row, [Q-044](questions_open_topics.md#q-044---test1-masked-panels-time-out-in-blind-search) (new next action and closure) and [Q-047](questions_open_topics.md#q-047---r2-link-acceptance-margin-and-agreement-with-plate-solves) (the false-link risk now carries more weight).
- **Checked** Content and link review of the edited sections; documentation only, no application tests.
- **Next** R3: camera model with central-crop anchors, consistency check, pose propagation, catalog matching, bundle adjustment and camera-model rendering, with Test1 as the first merge.

### 2026-11-29 - R3: relative bundle adjustment of star-linked panels

- **Changed**
  - New [`alignment/bundle.py`](src/astromosaic/alignment/bundle.py) adjusts each star-linked component in a relative frame fixed to its most connected panel. Initial poses come from a maximum-inlier spanning tree. `least_squares` uses a sparse Jacobian, a `soft_l1` loss and up to three rounds of outlier rejection (5σ, at least 3 px).
  - Lens: the adjustment starts from the lens the links were refined with and fits the focal length and k1. With at least 400 matches it also tries k2 and the principal point and keeps them when P95 drops by at least 10% (plan Section 5.1, "decentering signal"). The parameters are scaled alike (log focal scale, principal point in focal units); with pixel units the solver needed 1,172–2,687 evaluations instead of 22–33.
  - `astromosaic align PROJECT` now runs the adjustment and adds an `adjustment` section: status `unanchored`, the lens, residuals before and after, loop closures, rotations and per-edge and per-panel residuals. `--links-only` skips it. Nothing is saved in the project yet.
- **Checked**
  - New synthetic test: an 8-panel 360° ring with a decentered lens (+12, −15 px), every link rotation perturbed by 0.02° and 30 wrong pairs injected. The principal point is recovered within 1.5 px, the wrong pairs are rejected, and pixel transfer between neighbors stays below 1 px (median below 0.3 px).
  - `panaroma1` (23 panels, 72 links, 20,075 matches): P50/P95 0.34/0.81 px, against 3.2/37 px on the spanning tree. The loop-closure median drops from 9.0 to 0.35 px, and 4.1 s are spent in the adjustment. Fitted lens: 6,022.6 px, k1 −0.080, k2 +0.022, principal point (+30, −36) px. With only the focal length and k1, P50 stays at 2.4 px.
  - Test1 (one link, 439 matches): P50/P95 0.19/0.52 px, against 1.07/2.96 px for the link alone. A first run showed 5.3 px because the adjustment started from the seed lens instead of the link's refined lens. This is fixed.
  - Both data sets meet the Section 2.2 overlap target (P50 0.5, P95 1.0 px). The Test1 lens extrapolation outside the overlap is unverified ([Q-048](questions_open_topics.md#q-048---extended-lens-terms-fitted-from-few-links)).
  - Full suite (`python -m pytest`): 325 passed, 38 skipped. Ruff passes, and mypy reports only the 10 earlier errors. `pytest.exe` alone fails to import `tools` in two tests; `python -m pytest` puts the checkout on the path.
- **Next** R3: persist the alignment solution in the manifest and render through camera-model warp maps, so that an unanchored `panaroma1` export can be checked. After that, central-crop anchors and the consistency check.

### 2026-11-29 - R3: persisted alignment solution (manifest version 11)

- **Changed**
  - New [`alignment/solution.py`](src/astromosaic/alignment/solution.py): `AlignmentSolution` with one frame per adjusted component (reference panel, status `unanchored`, lens, fitted terms, matches and P50/P95) and one placement per project panel (`unanchored` with frame, rotation vector and residuals, or `unplaced`). `camera(i)` returns the panel's `PanelCamera` in its frame.
  - Manifest version 11 adds an `alignment` section ([`storage/project.py`](src/astromosaic/storage/project.py)). The solution carries a key over the ordered panel source fingerprints. `current_alignment()` returns it only while the panels match; `save_project` drops a stale solution, so older readers stay usable when nothing is aligned. Versions 1–10 still open, and a pre-11 manifest with an `alignment` section is rejected.
  - `astromosaic align PROJECT --save` writes the solution into the project and reports the placed and unplaced panels. `--save` with `--links-only` is an error. The replace is not cancellation-guarded (the atomic writer allows that only for new paths); cancellation is checked just before it.
- **Checked**
  - Four new tests: version 11 round trip and pixel transfer through the saved cameras; stale solutions after reorder, removal and a changed source; rejection before version 11; inconsistent records.
  - Test1 (scratch copy): `align --save` in 16.8 s, 2 panels placed, P50/P95 0.19/0.52 px, reloads as version 11 with a current solution.
  - `panaroma1` (scratch project over the R0 linear TIFFs): `align --save` in 4 min 6 s end to end, all 23 panels placed, P50/P95 0.34/0.81 px, lens unchanged from the previous entry, and it reloads with a current solution. The total time is far above the 30 s align target; detection and linking dominate (Q-047 host slowdown still open).
  - Full suite (`python -m pytest`): 329 passed, 38 skipped. Ruff passes, and mypy reports only the 10 earlier errors. `test_command_panel_runs_saved_projects_and_cleans_cancelled_exports` failed once while the `panaroma1` run loaded the host, and passed on its own with and without this change.
- **Next** R3: camera-model geometry in the renderer (TAN/ZEA output grids evaluated in NumPy), so an unanchored `panaroma1` export can be checked; then central-crop anchors and the consistency check.

### 2026-11-29 - R3: camera-model geometry in the renderer

- **Changed**
  - New [`geometry/camera_sky.py`](src/astromosaic/geometry/camera_sky.py): `CameraGeometry` maps panel pixels through the lens model and rotation in NumPy, with the same `forward`/`inverse` interface as the WCS `PanelGeometry`. The warp node grids, footprints, framing, photo fit and outlines accept either (`SkyGeometry`).
  - A new `camera_footprint` bounds a camera panel from 65 samples per detector edge, padded by the largest gap between samples, so tiles still skip panels they cannot touch.
  - `AlignmentSolution.render_cameras(frame)` levels an unanchored frame for display: the pole follows the panels' mean image "up", so latitude acts like altitude, and longitude zero is the mean viewing direction. Relative poses are unchanged.
  - Project renders ([`storage/project.py`](src/astromosaic/storage/project.py)) use a current alignment when one exists: the frame that places most selected sky panels replaces their WCS sidecars, and sky panels outside it are left out. Refinement is not repeated, because the bundle adjustment already registered the stars.
  - An unanchored render ignores the saved center and fits its grid at the saved scale ([`pipeline/mosaic.py`](src/astromosaic/pipeline/mosaic.py)). Its header has no celestial WCS and carries `AMFRAME = 'UNANCHORED'`.
  - Deviation from the plan: the output TAN/ZEA grid still uses the WCS library (wcslib, C) and an Astropy `SkyCoord` carries the directions. Only the panel side is NumPy. A pure NumPy output grid waits for a measured need.
- **Checked**
  - Four new tests ([`test_camera_rendering.py`](tests/numerical/test_camera_rendering.py)): camera geometry round trip and rays behind the lens; leveling keeps relative poses; an anchored two-panel render matches a smooth synthetic sky within 2e-3 everywhere, including the overlap; an unanchored render fits its own grid and writes no sky WCS.
  - `panaroma1` (scratch copy of the aligned project, 120″/px): all 23 panels render into one full-disk ZEA view (5,244 × 5,255). The photo export took 2 min 58 s, with photo preparation taking most of it; the linear export took 45 s. Full-resolution crops across seams show single stars, and M31 is visible. Panel brightness steps remain, because photo brightness matching was off.
  - Full suite (`python -m pytest`): 333 passed, 38 skipped. Ruff passes, and mypy reports only the 10 earlier errors.
- **Next** R3: central-crop anchors and the anchor consistency check, so aligned frames get a sky WCS; then the export targets and a desktop check of the aligned preview.

### 2026-12-05 - SG S1 - Changed: glints on lit foliage are not stars

- **Changed:** New [`pipeline/peak_shape.py`](src/astromosaic/pipeline/peak_shape.py) measures each thumbnail peak on the source pixels. A peak wider than 1.6 times the frame's typical star is a glint when wide peaks are at least half of the peaks, and at least three, in the 31-cell star window. Glints do not count as stars in the sky estimate (`tonal_sky.foreground_cells(glints=...)`). `sky_ground.panel_mask_estimate` reads the thumbnail and the glints from one open source; `auto-masks` and the desktop editor use it. Records: [research follow-up](docs/sky-segmentation-research.md#follow-up-improving-our-estimator), design Section 6.1.
- **Verified:** New tests for wide peaks, lone wide peaks, coarse cells, cancellation, the estimator and a lit-tree project. Real sets with manual tags cleared: all 33 panels *Auto*; `panaroma1` panel 2 ground 31% → 75% (the pines), panel 6 lit crown now ground; `pano16-denoise` and `pano16` within 0.2 points. A first version without the cluster rule turned the sky around the `pano16-denoise` tree into ground and was fixed. The desktop mask-proposal test now pauses the thumbnail read in `sky_ground`, where the job reads it. Full suite 604 passed, 40 skipped; Ruff clean; mypy 26 errors, the same list as at `9e46bd5` measured in a clean worktree (no new errors; the branch baseline is 26, not the 22 recorded earlier, because of four test annotations in `test_desktop_sky_ground.py`).
- **Next:** Owner: review the sheets and approve the merge of `sg1-roles-masks`. Precise edges at full resolution remain S3.

### 2026-12-05 - Installed Graphify as a developer tool

- **Changed:** Graphify 0.9.126 (`graphifyy`) lives in its own venv at `.tooling/graphify-venv` (gitignored, not a project dependency, not in `poetry.lock`). Project-scoped skill in `.claude/skills/graphify/`, a `## graphify` section in `CLAUDE.md`, and `/graphify-out/` in `.gitignore`. The installer's PreToolUse hooks were not kept: `.claude/settings.json` stays empty because the `graphify` command is not on PATH.
- **Checked:** `graphify update .` built an AST-only graph in 12 s (6254 nodes, 20958 edges, no LLM, nothing uploaded). `graphify query` returned the sky/ground mask modules.
- **Next:** Run `/graphify .` only if the owner wants the semantic pass over docs; it sends text to the model.
- **Calibration:** `.graphifyignore` drops `progression.md`, `questions_open_topics.md`, `.claude/`, `.superpowers/`, `packaging/` and `poetry.lock` (347 files, 5714 nodes, 228 communities). Queries for sky/ground masks, WCS composition, alignment and export tiling land on the right modules. `tools/phase*` check scripts still rank in some results and were kept.
- **Auto-update:** Stop hook `.claude/hooks/graphify_update.py`, registered as the only entry in `.claude/settings.json` (the earlier project hooks stay unregistered). It runs the AST-only update when `src/`, `tests/`, `tools/`, `docs/`, `examples/` or root Markdown are newer than `graph.json`, skips when `stop_hook_active`, never blocks (always exit 0). Checked by hand: stale run rebuilds and refreshes the mtime, the next run is a no-op; Ruff clean. Not checked inside a live Stop event.

### 2026-12-05 - S2 ground-stitch code review (agent)

- **Changed:** Review report [ground-stitch-2026-12-05-qwen4.md](docs/ground-stitch-2026-12-05-qwen4.md) covering `ground_links.py`, `ground_solution.py`, `ground_solve.py`, `ground_stitch_features.py` and `ground_align.py` at `a557a35`. No code changes.
- **Checked:** 25 numerical ground tests and 58 ground integration tests pass (18 real-data tests skipped). Findings F1-F8 recorded: private cross-module imports (`_batch_rotations`, `_spread`), undocumented magic numbers (272 bytes/view pixel, `contrastThreshold=0.018`), `GroundPlacement.matches` counts inliers not fit matches, mixed-size projects cannot ground-stitch, `_SIFT_LOCK` serializes detection (accepted), silent empty features, O(n^2) ground pairs, minor style items.
- **Next:** Small follow-up commit for the private imports and the `matches` meaning; register entry Q-058 tracks the findings.

### 2026-12-05 - S1 roles/masks code review (agent)

- **Changed:** Review report [roles-masks-2026-12-05-qwen4.md](docs/roles-masks-2026-12-05-qwen4.md) covering the S1 section (commits `37275c3`..`52de6b0`): `peak_shape.py`, `sky_ground_mask.py`, `sky_ground.py`, the `tonal_sky` glint split, `core/masks.py`, manifest 16 in `storage/project.py`, the `set-mode`/`set-role`/`auto-masks` CLI commands and the S1 UI changes. No code changes.
- **Checked:** 63 S1-specific tests pass (peak shape, sky/ground mask, mask preview, sky-ground project, 18 desktop tests); Ruff clean on the touched modules. Findings F1-F6: `project_window.py` at 3310 lines, the disagreement double-equality reading like agreement, `_tile_step` exceeding the budget at its floor, silent glint fallback below 20 measurable peaks, the auto-mask policy restated in CLI/UI/pipeline, minor style items.
- **Next:** One-line fixes for F2/F3 when convenient; plan the `project_window.py` split before S3; register entry Q-059 tracks the findings.

### 2026-12-05 - S1 review fixes F2/F3/F5/F6

- **Changed:** `sky_ground_mask.estimate_mask` names the horizon/ground mismatch and computes the ground fraction once (F2, F6); `peak_shape._tile_step` documents its 64 px floor, `WIDE_FACTOR` is private and the Gaussian FWHM factor is a named constant (F3, F6); new `sky_ground.is_manual_sky` replaces the restated predicate in `cli/project.py` (F5); `foreground_cells` docstring says the glint filter belongs to the mask estimate (F6). No behaviour change.
- **Checked:** 65 S1 and tonal-sky tests pass; Ruff clean; mypy unchanged at 26 errors.
- **Next:** F4 (flag when glint suppression falls back) with the next mask-tuning pass; plan the `project_window.py` split (F1) before S3.

### 2026-12-05 - S1 review fix F4 (glint fallback visible)

- **Changed:** `peak_shape.glint_peaks` returns the glints and whether they could be looked for (at least 20 measurable peaks); `MaskEstimate.glints_unchecked` carries it and `estimate_panel_masks` adds a "too few measurable stars to tell glints from stars; check the mask." line to `problems` for panels with a mask. `wide_peaks` is unchanged.
- **Checked:** New `glint_peaks` test; three existing tests now expect the note on small synthetic frames. Full suite: 2 failures before the `test_project.py` fix (one new, one known `tools` import), now only the known one; 7 known collection errors. Ruff clean; mypy unchanged at 26.
- **Next:** Plan the `project_window.py` split (F1) before S3.

### 2026-12-05 - S3 plan (two-layer composition)

- **Changed:** Wrote [the S3 plan](docs/superpowers/plans/2026-12-05-sky-ground-s3-composition.md): 11 tasks in two parts. Part A is the CPU path (automatic ground placement `G`, ground render inputs, two-layer tile composition with `alpha`, horizon gap fill, guided-filter edge refinement, project/CLI/export wiring, real-data acceptance with an owner gate). Part B is the GPU scene and compositor and the layer views. No code changed.
- **Checked:** Plan checked against spec sections 6.2, 8, 9, 10 and 11 and against `mosaic.py`, `layers.py`, `gpu_scene.py`, `storage/project.py` and the S2 ground solution; no tests run.
- **Next:** Choose the execution method, then run Part A and stop at the owner gate (Task 7) before Part B. Decisions to confirm: `G` derived at render time and not stored until S4; Q-060 for flagging masks with columns that have no boundary.

### 2026-12-05 - S3 composition (two-layer Sky + Ground)

- **Changed:** Branch `sg3-composition`: automatic ground placement `G`, ground render inputs, CPU two-layer composition with the smoothed `α`, omni-directional horizon gap fill with report, edge refinement, composition/ground/alpha exports (desktop and CLI `--layer`, `--alpha-output`), GPU two-layer compositor, and layer views (Composite, Sky only, Ground only, Horizon check) in the desktop preview. Owner gate on `pano16-denoise` after two fixes (tree gap, colour difference): accepted.
- **Checked:** Targeted tests per task green; real-data composition ran on `pano16-denoise` (5 ground panels, none left out); Ruff clean, mypy at 26. Not measured to target: composition time 7x-58x the sky export (target 1.6x). Open items in Q-060.
- **Next:** Fresh whole-branch review, one fix pass, then merge approval from the owner; S4 (drag target, typed offset, *Ground exposure*).

### 2026-12-06 - S2 review follow-up F1 and F3

- **Changed:** `alignment/links.py` exposes `batch_rotations` and `coverage_spread` as public names, and `ground_links.py` imports them; `GroundPlacement` documents that `matches` counts accepted inliers including held-out ones. Q-058 updated.
- **Checked:** 39 ground and panel-link tests pass (the known `tools` import failure remains); Ruff clean; mypy unchanged at 26.
- **Next:** F2/F6 when those files next change; document the mixed-size limitation (F4) in the workflow docs.

### 2026-12-06 - S2 review follow-up F2 and F6

- **Changed:** `ground_stitch_features.py` documents the 272 bytes per view pixel reserve and the SIFT contrast threshold; `GroundFeatures.empty_reason` names why no features were found (no ground label, margin removed every cell, too few valid pixels, cells outside the valid image, SIFT found nothing) and `solve_ground` shows it as the unplaced reason.
- **Checked:** Two new tests (RED then GREEN) and 37 ground tests pass; Ruff clean; mypy unchanged at 26.
- **Next:** Document the mixed-size limitation (F4) in the workflow docs.

### 2026-12-06 - S2 review follow-up F4

- **Changed:** [workflows.md](docs/workflows.md) gains "Ground stitch in Sky + Ground mode", stating that the stage uses one lens and leaves panels of other source sizes unplaced (`no lens group`). Q-058 updated; F1-F4 and F6 are done, F5, F7 and F8 stay notes.
- **Checked:** Documentation only; content and link review. Not run: application tests.
- **Next:** Decide in a later phase whether multi-size projects need per-size-group solving.

### 2026-12-06 - S3 review follow-up F1-F6, F8

- **Changed:** F1: the layered render keeps the plain (unfilled) sky beside the wrapped source, so gap, fallback and widest-gap reports are right in photo and preview modes (tonal-solved scientific exports were not affected). F2: the gap fit tolerates a zero-spread strip. F3: the gap fill works only on the fill box plus its smoothing halo, 3-5x faster on synthetic panels with bit-identical output; `budget` is enforced. F4: gap band capped at a quarter of the frame height, edge-refiner cancellation, one refiner per panel across both layer sets. F5: widest contiguous gap across tiles, preview counts in output pixels. F6: no error-text matching for the sRGB retry, `_share_tone` matches by file name, the composition and alpha files appear together or not at all. F8: alpha computed only when needed, HISTORY line mentions bit 4, `_unit` rejects a zero vector. S4 radius left at `max(2, cell)` (the plan's `cell // 2` fails the ridge test). Q-060 item 3 resolved.
- **Checked:** New tests in `test_horizon_gap`, `test_composition_gap_report`, `test_edge_refine`, `test_layer_sets_robustness`, `test_ground_placement`; Ruff clean. Not checked: real-data composition time on `pano16-denoise`; several real-data tests skip without their references. F7 (separable GPU blur, cached FBOs) and spec items S1-S3, S5 stay open.
- **Next:** Time the composition on `pano16-denoise`; pass `context` to `EdgeRefiner.for_panel` and raise a typed sRGB error from `mosaic.py`.

### 2026-12-06 - Q-055 closed, ground residual target dropped

- **Changed:** Q-055 moved to Resolved Topics on the owner's decision. The 1.5 px held-out ground residual is no longer a target; the number (11.6 px P95 pooled) stays reported. Updated [core_base_update.md](docs/core_base_update.md) (S2 line) and the sky/ground design spec.
- **Checked:** Documentation only; content review. Not run: application tests. The closure rests on the owner's acceptance of the S3 render, with no new objective ridge measurement.
- **Next:** Link 3-4 (14.9 px) stays unexplained; refine ground matches at full resolution only if a later scene shows a doubled edge. Owner: merge approvals for `sg1-roles-masks` and `sg2-ground-stitch`.

### 2026-12-06 - SG S4a composition timing (Tasks 1-2)

- **Changed:** Branch `sg-s4-fine-adjustment`. New harness [`tools/composition_benchmark.py`](tools/composition_benchmark.py) times the warm sky and composition exports (`--photo` for the photo exports). The real-data project is a Sky + Ground copy `data/pano16_denoise/s4_sg.astromosaic` (not versioned: `set-mode sky-ground`, `set-role` auto, `auto-masks`, `align --save`; 5 ground panels placed). Profile of one warm photo composition (3656 x 1128): per-layer tile work summed over threads was sky 18.0 s, ground 13.1 s (the 8 top tiles rendered every ground panel and kept no pixel), plain sky re-render for the gap codes 7.2 s on 13 tiles, and serial preparation 2.8 s (gap fits 1.9 s) against 0.2 s for the sky export. Fixes, output pixels and codes unchanged: a panel whose mask cells (plus refiner halo and gap reach) cannot reach a tile window is not read (`ContentReach`); the plain sky render that tags gap pixels computes coverage only (no sampling, correction or blending); the gap models of the five panels are fitted in parallel.
- **Checked:** Baseline sky 3.57 s, composition 12.13 s, ratio 3.39. After the fixes sky 3.15 s, composition 8.18 s, ratio 2.59 (target 2.0). The write phase alone is 2.07x the sky write; the remaining excess is the gap fit, which reads the raw TIFF (1.2 s). New tests: content-reach work count, identical pixels and codes in all five views with the skip off, coverage-only equals full plain validity, parallel and serial gap models equal; `test_composition.py`, `test_horizon_gap.py`, `test_composition_gap_report.py` pass.
- **Next:** Owner decision on the 2.0 target (accept 2.6x, or cache the gap models across runs); Task 3 (layered scene in the preview job).

### 2026-12-06 - SG S4 fine adjustment (S4a Tasks 3-6, S4b)

- **Changed:** Branch `sg-s4-fine-adjustment`. S4a: the composition preview job builds a layered GPU scene (sky and ground panels tagged by layer), and the desktop viewer shows the composition, sky and ground views on the GPU without a CPU rebuild. S4b: a ground offset (yaw, pitch, roll relative to the automatic placement, plus EV) is saved in manifest version 18, written only when the offset is non-zero, so unchanged projects stay at 17 and export byte-identical to S3. The offset turns the ground placement in a level frame taken from the sky cameras (+yaw right, +pitch up, +roll counterclockwise); EV scales the ground panels' corrections by `2**ev`. New CLI `project set-ground-offset` (`--yaw --pitch --roll --ev --reset --json`; refuses non Sky + Ground projects and stale ground solutions with exit code 1); exports report the offset. Mosaic Settings has a Layers tab with typed angles, EV and Reset. The viewer has a *Drag: Panorama | Ground layer* switch: dragging the ground moves only the ground layer live on the GPU (a relative turn and gain uniform, no texture rebuild); Esc cancels; release commits one *Adjust ground layer* history step. `level_frame` now picks the image axes with the widest spread (a pitch moved the ground sideways before). `GroundOffset.normalized()` keeps typed in-range angles exact.
- **Checked:** Full suite with OpenGL: numerical 569 passed, 1 skipped (4.4 min); integration 270 passed, 37 skipped (49.8 min; `test_real_composition.py::test_pano16_denoise_composition` alone takes 33 min). Ruff clean; mypy 26 errors, unchanged. On `pano16-denoise` (`s4_sg`, RTX 4070, 1600 x 900, 10 panels, 200 steps) the drag frame time P95 is 5.70 ms ground move, 5.77 ms ground roll, 5.08 ms panorama move, 4.66 ms panorama roll (target 33 ms). A dragged offset equals the typed one to 3.6e-14 degrees over 50 drags; the reset copy exports byte-identical to S3; an offset copy (0.8, -0.3, 0.5, EV 0.4) reopens exactly and changes 580,894 composition pixels; the CLI photo export equals the in-process render. The composition/sky export ratio stays 2.59x against the 2.0x target ([Q-060](questions_open_topics.md#q-060---s3-open-items-composition)).
- **Final review:** A fresh reviewer found one Important issue: Mosaic Settings rounded the saved offset to two decimals and clamped EV to +-6 on any OK, adding a false history step. Untouched fields now keep the saved value. A parallel gap fit that misses its share of the working budget is now refitted alone with the whole budget (an export that worked before could fail under `--memory-mib`). After the fixes the numerical suite and the covering integration files passed (651 passed, 1 skipped); the 55-minute full suite was not rerun. Deferred minors: EV has no upper bound, a hand-edited manifest offset is not normalized on load, a GPU layer-view switch can leave a stale CPU frame after a GPU fallback, and an existing `-alpha.tif` fails the export only after review.
- **Packaged:** Beta 43 built from a clean worktree of `c8642aff7a39f9786af1835561b892a5ff2bd574` into `dist/AstroMosaic-0.1.0b43-windows-x64/` and `dist/astromosaic-cli-0.1.0b43-windows-x64/` with `BUILD-INFO.json` (desktop launcher SHA-256 `49ACF313...60CE`). The CLI reports `0.1.0b43`; the packaged `set-ground-offset` writes `data/pano16_denoise/s4_pkg.astromosaic` (0.8, -0.3, 0.5, EV 0.4), and its composition photo export has the same decoded pixels as the source export. The desktop title is `AstroMosaic 0.1.0b43 (Beta)`; the packaged desktop check passes on CPU and OpenGL with the GPU scene active. The ground drag, drag switch and Layers tab were not exercised by hand in the package.
- **Next:** Owner: decide the 2.0x ratio (accept 2.6x or cache the gap models), check drag, typed offset and EV on `pano16-denoise` in beta 43, and approve the merge of `sg-s4-fine-adjustment`.

### 2026-12-06 - SG S4 merged

- **Changed:** The owner accepted the 2.59x composition/sky export ratio (no gap-model cache) and approved the merge. `sg-s4-fine-adjustment` is merged into `main`; Q-060 item 2 is resolved.
- **Checked:** No code change since the S4 results entry; the merged tree is the verified branch plus this record.
- **Next:** Deferred S4 minors (Q-060) in a small follow-up; next SG stage.

### 2026-12-06 - SG S4 deferred minors

- **Changed:** Branch `sg-s4-minors`. `GroundOffset` refuses an EV beyond ±16 (`MAX_GROUND_EV`, as a panel's photo EV), so `set-ground-offset --ev 1100` exits 1 instead of saving an offset that cannot export. A loaded manifest offset is normalized (yaw 360 reads as 0). The GPU viewer reports a lost layered scene (`OpenGLPreview.scene_lost`, `SkyViewport.layered_scene_lost`, also on a full GPU fallback); when the layer view changed on the GPU scene alone, the project window clears the outdated layer report and renders the selected view on the CPU. The desktop composition export refuses an existing `<file>-alpha.tif` before the job starts.
- **Checked:** New tests (each failed first): EV limit in the model and the CLI, normalization on load, rebuild after scene loss with a switched view and no rebuild without one, the `scene_lost` signal, the alpha refusal. A new test checks that the GPU scene preview reports the same `LayerReport` as the CPU preview; it passed at once (current behavior, now covered). The covering files passed (93 passed; GPU and OpenGL files alone 56 + 2 passed natively). Ruff clean; mypy 26 errors, unchanged. The full suite was not run.
- **Next:** Owner approval to merge `sg-s4-minors`; Q-060 item 1 (*Review* flags) with a later stage.

### 2026-12-06 - Q-060 closed

- **Changed:** Owner decision: masks with columns that have no sky/ground boundary get no *Review* flag. On 2026-12-06 automatic masks had boundary-less columns in pano16-denoise and pano16 panel 4 (17% all sky) and in 9 of 16 masked panaroma1 panels (3-7% all ground in 3, 23-90% all sky in 6), all correct masks the owner accepted. Two-label masks label every cell, so these columns render with their labels and no hole, and an all-sky or all-ground column has no edge to refine. The sky + ground design (Section 6.2) and Q-060 record the decision; Q-060 is closed. No code change.
- **Checked:** Measured with `estimate_panel_masks` on `pano16-denoise`, `pano16` and `panaroma1`.
- **Next:** Owner approval to merge `sg-s4-minors`.


### 2026-12-06 - Sky + Ground composition controls

- **Changed:** Branch `sg-composition-controls`. In a Sky + Ground project the desktop *Composition* layer showed the 2D-path hint "Apply editable foreground masks and choose Layers → Align Foreground." and kept Preview and Export disabled, because `ProjectWindow._layer_controls` still ran the Phase 3E checks (`current_foreground()` is None). Owner report from `data/pano16_denoise/s4_sg.astromosaic`. The composition now needs sky panels and a current ground solution (otherwise "The ground solution is missing or stale; run Align."), and its summary shows the sky grid line. Composition references also require every non-sky panel's source to be linked. Tests and the beta 43 check had started the preview in code, never through the button.
- **Checked:** New desktop test (failed first): Preview and Export are enabled on an aligned scene project and disabled without a ground solution. All desktop integration files passed (68 passed, 2 skipped). On `s4_sg` the window shows the Sky + Ground summary with Preview and Export enabled. Ruff clean; mypy 26 errors, unchanged. Full suite not run.
- **Next:** Owner approval to merge; beta 0.1.0b44 for the hand check of the composition, the ground drag and the ground seams (S5 input).

### 2026-12-06 - Beta 0.1.0b44

- **Changed:** `sg-composition-controls` merged into `main` (owner approval). Version `0.1.0b44` at `3a4a6829ba0b34bad740c5e682c83e27f8c76582` (S4 minors, Q-060 closure, Sky + Ground composition controls). Built from a clean clone into `dist/AstroMosaic-0.1.0b44-windows-x64/` and `dist/astromosaic-cli-0.1.0b44-windows-x64/` with `BUILD-INFO.json` (desktop launcher SHA-256 `AD79BD65...8AE8`, CLI `220D4CF6...03BC`).
- **Checked:** Source: the desktop integration files passed (68 passed, 2 skipped); Ruff clean; mypy 26 errors, unchanged; full suite not run. Packaged: CLI `--version` reports `0.1.0b44`; the packaged desktop check passes on CPU and OpenGL with the GPU scene active (RTX 4070). In the packaged desktop on the second monitor, `data/pano16_denoise/s4_sg.astromosaic` with *Composition* shows "Sky + Ground composition", *Build Preview* rendered the composition on the GPU scene through the button, and *Export Mosaic* is enabled. The title is `s4_sg.astromosaic — AstroMosaic 0.1.0b44 (Beta)`. A composition export, the ground drag, typed offset and EV were not exercised by hand.
- **Next:** Owner: hand check in beta 44, including any brightness steps between ground panels in the composition (S5 input). Then S5 design.

### 2026-12-06 - Native detail over a drag

- **Changed:** Branch `sg-drag-detail`. Owner report from beta 44: 3-5 s into a ground drag, a still image replaced the moving ground (readout "OpenGL · GPU mosaic + native samples", zoom 136%). Cause: a native-samples detail job (`PreviewDetailJob`, a CPU render of the visible window at the saved offset) started before the drag finished during it; `SkyViewport.set_detail` drew it over the live GPU scene. The press clears the detail but did not stop a running job. `set_detail` now refuses a detail while a sky or ground drag is active; the release rebuilds the preview.
- **Checked:** New viewport test (failed first): a detail that arrives during a ground drag is not shown. Viewport and Sky + Ground desktop files passed (53 passed, 2 skipped). Ruff check clean; mypy 26 errors, unchanged. Not checked in a package or by hand yet.
- **Next:** Owner approval to merge and a beta 45 for the hand check.

### 2026-12-06 - Ground keeps gains and vignetting only

- **Changed:** Branch `sg-ground-tone` (on top of `sg-drag-detail`). Owner report from beta 44: on `s4_sg` the cliff showed a dark blue patch, a hard vertical seam and a hazy panel. Cause: each ground panel borrowed its sky twin's whole correction, including the sky-fitted offsets and gradients (and the legacy background terms); 4 of 5 ground panels carried them with no sky weight. `ground_corrections` now keeps only the gains and the lens vignetting (Section 8.5 of the Sky + Ground design), in the CPU render, the exports and the GPU scene. This is the first step of the S5 ground tone work; a ground-only gain solve on ground overlaps is still open.
- **Checked:** New test (failed first): a ground correction keeps gain, tonal gain, vignetting, center and radius, and drops offsets, gradients and background. Numerical ground/composition/tonal/layer tests 135 passed, 3 skipped; ground, composition and Sky + Ground integration files 115 passed, 18 skipped; native OpenGL numerical tests 56 passed. On `s4_sg` the ground view equals the gains-only trial render exactly and differs from before by up to 0.287 in linear units; the patch, seam and haze are gone in the trial comparison. Ruff check clean; mypy 26 errors, unchanged. `test_real_composition.py` (33 min, no tone reference) and the full suite were not run. Not packaged.
- **Next:** Owner approval to merge `sg-drag-detail` and `sg-ground-tone`; then the S5 design (ground gain solve, separate ground frames, 2D path retirement).

### 2026-12-06 - Desktop composition photo export

- **Changed:** Branch `sg-composition-photo-export`. Owner report from beta 44: exporting the composition of `s4_sg` stopped at "Export review failed. DSC07211.tiff uses sRGB-encoded samples. Scientific rendering requires linear panels with a common brightness scale." The desktop offered the photo export only for the Sky layer (`PreviewState.photo_overview` required `layer == "sky"`), so a composition went to the linear export, which sRGB camera TIFFs cannot produce; the CLI photo path (`render_project_composition_photo`) was never reachable from the desktop. Now a covered sRGB composition or ground preview of a Sky + Ground project is a photo overview; its review sizes the layer plan on the saved sky grid; `MosaicJob` renders it through `render_project_composition_photo`; the alpha file is offered and checked for the photo export too. The sRGB ICC test helper moved to `tests/composition_scene.py` (`srgb_icc`).
- **Checked:** New desktop test (failed first at the same point as the owner's export): sRGB-tagged scene panels build the composition preview, the button reads *Export Photo Mosaic…*, the review is a photo with alpha, and the export writes an RGBA TIFF. Desktop integration files 69 passed, 2 skipped; layer-set robustness, preview state and composition export 22 passed. On `s4_sg` the window offers the photo export, the review reads sRGB photo, Composition, 3,656 × 1,128 px, and the export writes the TIFF (3,152,925 covered pixels) and its alpha file. Ruff check clean; mypy 26 errors, unchanged. Full suite not run; not packaged.
- **Next:** Owner approval to merge; beta 45 with the drag, ground tone and export fixes.

### 2026-12-06 - Lead and coder workflow with agy

- **Changed:** Owner decision: Claude leads (plans, splits, briefs, reviews, records) and the Antigravity CLI on `gemini-4-hydrogen-medium` writes routine code, to save Claude tokens. Removed the `agy-hydrogen-medium` subagent (an extra Claude agent per task, read-only by default). Added `.claude/agy/`: `run.py` (prepends `CODER_RULES.md` to a brief, runs agy in accept-edits mode, runs the brief's `## Checks` itself, sends failures back to the same agy conversation for up to 2 fix rounds, prints a short report, flags protected-file edits and commits, keeps the full log in the ignored `runs/`), `CODER_RULES.md` and `BRIEF_TEMPLATE.md`. CLAUDE.md describes which work goes to agy (option A: routine work; numerical, WCS, registration, export correctness and records stay with the lead).
- **Checked:** agy 1.5.25 in headless mode refuses every shell command unless an allow rule matches the exact command line (prefix and `*` rules did not match), so the runner runs the checks instead. Smoke task: agy created a function and its test, both checks passed (15 s). Fix-loop task: a failing test went back to agy, which fixed the code and then reported `blocked` correctly on a defect in the test file it was told not to edit; after the test was corrected, the check passed. Smoke files removed. No product code changed.
- **Next:** Use the workflow on the next routine task and adjust the brief template or rules from what it shows.

### 2026-12-06 - agy code reviewer

- **Changed:** Added a read-only reviewer on `gemini-4-neon-medium`: `.claude/agy/review.py` writes the diff of the given paths (tracked against `--base`, plus untracked files) to the ignored `runs/` folder, the reviewer reads it in plan mode with the brief, and only its report block is printed. `REVIEWER_RULES.md` sets the scope (correctness, project rules, tests, scope; no ruff-style findings), severities and the report format (`VERDICT`, `FINDINGS` with `path:line`, failing input and fix, `TESTS`, `SCOPE`). `run.py` calls the reviewer after the checks pass (`--no-review` skips it). CLAUDE.md states that the lead confirms each high or medium finding before acting on it.
- **Checked:** A seeded module (NaN propagation, divide by zero on a constant image, float64 output, no test) got `block` with all four defects at the right lines plus empty-input and integer-overflow findings. Full pipeline: agy wrote a correct `normalize()` with 6 tests, both checks passed, and the review returned `approve` with one low finding (overflow for spans near 1e308). Probe files removed; ruff clean on the scripts.
- **Next:** Use coder and reviewer on the next routine task.

### 2026-12-06 - agy team as a project skill

- **Changed:** Moved the coder and reviewer setup from `.claude/agy/` and CLAUDE.md into the project skill `.claude/skills/agy-team/` (`SKILL.md`, `scripts/run.py`, `scripts/review.py`, `CODER_RULES.md`, `REVIEWER_RULES.md`, `BRIEF_TEMPLATE.md`; logs in the ignored `runs/`). CLAUDE.md keeps one paragraph: the lead role, which work goes to the skill and which stays with the lead. This keeps about 700 words out of every session's context; the details load only when the skill is used.
- **Checked:** The skill appears in the skill list. Smoke task from the new location: agy wrote the function and test, both checks passed, the review returned `approve` with no findings, logs went to the new `runs/`, which git ignores. Smoke files removed; ruff clean on the scripts.
- **Next:** Use the skill on the next routine task.

### 2026-12-06 - Beta 0.1.0b45

- **Changed:** Version `0.1.0b45` at `12db7224a5011524eff81b474b1a54936891d382` (`sg-drag-detail`, `sg-ground-tone` and `sg-composition-photo-export` on `main`, plus the agy-team skill). Built from a clean clone (`poetry check --lock`, `poetry sync --only main,build -E desktop -E gaia`) into `dist/AstroMosaic-0.1.0b45-windows-x64/` and `dist/astromosaic-cli-0.1.0b45-windows-x64/` with `BUILD-INFO.json` (desktop launcher SHA-256 `CB5F0AC5...6600`, CLI `12C5C1EE...EAF8`).
- **Checked:** Source: full suite (`python -m pytest`, without the 33 min `test_real_composition.py`) 811 passed, 41 skipped; Ruff clean; mypy 26 errors, unchanged. Packaged: CLI `--version` reports `0.1.0b45`; the packaged desktop check passes on CPU and OpenGL with the GPU scene active (RTX 4070). In the packaged desktop on the second monitor, `data/pano16_denoise/s4_sg.astromosaic` (title `s4_sg.astromosaic — AstroMosaic 0.1.0b45 (Beta)`): *Build Preview* rendered the composition on the GPU scene; *Export Photo Mosaic…* reviewed sRGB photo, Composition, 3,656 × 1,128 px and wrote an RGBA uint16 TIFF with 3,152,925 covered pixels (as from source) and the ground blend weight file; a ground drag held for 7 s stayed live with no native detail over it, then was undone and the project left unsaved. Ground tone was looked at only in the preview; typed offset and EV were not exercised by hand.
- **Next:** Owner: hand check in beta 45, including brightness steps between ground panels (S5 input). Then the S5 design.

### 2026-12-06 - agy-team live status and agents pane

- **Changed:** `run.py` and `review.py` now write `.claude/skills/agy-team/runs/status.json` at every stage (coding, checks, fixing round, review, done) with check results, verdict and agy's Gemini token use, and append each finished run to `runs/history.jsonl` (new `scripts/status.py`, atomic writes). A desktop mod `agy-monitor` (in the session's dev-mods folder, outside the repository) opens an Agents pane with `/agent-monitor` (`/agents` is a built-in command): the main agent's context, session cost split into main and subagents, and rate limits; each Claude subagent's status, tokens and cost; the agy run's stage, timer, checks, verdict and coder/reviewer tokens, plus today's totals. It polls every 2 s, redraws only on change, and shows the agy stage in the status line while a run is active. It costs no Claude tokens.
- **Checked:** `claude plugin validate` passes (only marketplace warnings: README, license, icon). `claude plugin test`: 2 tests pass (all three sections on the terminal and desktop surfaces, and the empty state). Real run: `status.json` read `coding` mid-run and `done` with both checks, `approve` and token counts at the end; `history.jsonl` got one line. Ruff clean. The pane itself is not yet seen in the app; it loads when the mod is enabled.
- **Next:** Open `/agent-monitor` in the app and check the pane on a real agy run.

### 2026-12-06 - Sky domes in ground masks (beta 45 halos)

- **Changed:** Branch `sg-sky-cells`. Owner report from beta 45: pale halos along the `s4_sg` cliff. Cause: the automatic masks label domes of plain sky 3-4 cells above the ridge and bushes as ground, beyond the 2-cell band of the pixel refinement; before beta 45 the ground layer carried the sky offsets, which hid them. New `sky_corrected_mask` ([`edge_refine.py`](src/astromosaic/pipeline/edge_refine.py)) returns such cells to the sky at render time before the pixel refinement (two-sided test on low and high brightness percentiles and median color against the nearest sky and ground reference cells, joined to the sky). Used by CPU export and GPU preview through `_prepare_mosaic`; cache mark `edge-refine-v2`. Saved masks and ground solutions are unchanged, so no re-Align.
- **Checked:** New tests (failed first): a 4-cell dome returns to the sky over dark and over bright ground, twigs stay ground, real ground cells stay ground. Edge, composition, layer, tonal, ground and Sky + Ground numerical and integration files 220 passed, 1 skipped (before the vectorization); edge tests 13 passed after it. On `s4_sg` the halo pixels return to the sky (x=1110: alpha 1.0 to 0.0 at rows 755-765), 7,046 pixels move to the sky, none to the ground, 2 of them dark. `panaroma1` (Sky + Ground copy with auto masks): returned cells fill the sky between the mask margin and the crowns; the lit crowns on panels 1 and 8 stay ground. Ruff clean; mypy 26 errors, unchanged. Time (2026-12-07, machine idle, CLI composition photo export of `s4_sg`, alternating runs with warm caches): `main` 13.3, 24.1 and 12.2 s, the branch 17.3, 17.6 and 16.4 s; median 13.3 s against 17.3 s, about 4 s (30%) more, about 1 s per panel for the correction. A cold decode cache costs 745 s (`main`) to 852 s (branch) once; it is rebuilt after a mask change or the `edge-refine-v2` mark, and switching between the two versions evicted the other's entries.
- **Next:** Owner approval to merge; beta 46 (its first composition preview or export rebuilds the decode cache once). Q-061 tracks the estimator.

### 2026-12-07 - Sky cells merged; S5 started

- **Changed:** `sg-sky-cells` is merged into `main` (`7727845`, owner approval). S5 started with owner decisions: the ground tonal solve keeps the sky-fitted lens vignetting and fits panel gains only; the S5 acceptance item for a real set with separate *Ground* frames is deferred (none of `pano16`, `pano16-denoise` or `panaroma1` has one; Q-062); the halo fix ships in the S5 beta, with no separate beta 46. Work split: the lead writes the ground gain solve core; agy-team does the 2D path retirement and the solve's wiring and tests.
- **Checked:** Records only.
- **Next:** Ground seam baseline on `s4_sg`; 2D path retirement brief.

### 2026-12-07 - S5 ground gain solve

- **Changed:** Branch `sg-s5-ground-tone`. New [`photometry/ground_tone.py`](src/astromosaic/photometry/ground_tone.py) and [`pipeline/ground_tone.py`](src/astromosaic/pipeline/ground_tone.py): each ground panel is rendered alone on a reduced composition grid (longest edge 1,536 px) with its shared sky gains and vignetting, the coverage is eroded by 4 px, and matched overlap pixels are split on a 16 px checkerboard into fit and held-out halves. A Huber IRLS fits one log gain per panel and channel; the panels that share a frame with the sky keep their mean log gain at zero per linked group, so *Ground exposure* keeps its meaning; vignetting stays from the sky (owner decision). `_layer_sets` applies the gains to `TonalTerms.gain` before the exposure, so the CPU render, the GPU scene and the exports share one fit (in-memory cache keyed on the output grid, sources, decode settings, geometry and corrections). agy wrote the tests; the agy reviewer's confirmed findings (cache key without the output grid and decode settings, empty set, dark overlaps, tall grids, Huber row weights) are fixed.
- **Checked:** Baseline on `s4_sg` (photo intent, beta 45 tone, held-out halves): ground seam steps 0.9-30.6% per channel, chromatic (a single achromatic gain left up to 19%). With the solve: 1-2 1.3%, 2-3 0.2%, 3-4 1.5%, 3-5 3.8%, 4-5 2.5% at worst per channel; the small non-adjacent 1-3 overlap keeps 18% in blue, where the 1-2-3 loop disagrees. Target ≤ 1% is not met on 4-5, 3-5 and 1-3 (blue). Images: `data/pano16_denoise/s5_tone/` (before/after). Tests: new 14 ground tone tests; composition, GPU scene, tonal, ground, CLI and desktop Sky + Ground files 169 passed, 1 skipped. Ruff clean; mypy 26 errors, unchanged. CLI composition photo export of `s4_sg`: 20.1-21.2 s (median 20.4 s) against 17.3 s before, about 3 s for the fit. Full suite not run; not packaged.
- **Next:** 2D path retirement in the CLI and storage with the manifest migration and the ADR; then the full suite and the S5 beta.

### 2026-12-07 - S5 2D path retirement

- **Changed:** Branch `sg-s5-retire-2d`, coded by agy-team from lead briefs and reviewed by the agy reviewer. Desktop: the *Layers* menu items Align Foreground, the control-point editor, Foreground Alignment Details, Propose Placement and Composition Settings and the *Foreground* layer are gone; Simple projects list Sky only, Sky + Ground projects Sky, Composition and Ground. CLI: `align-foreground`, `propose-placement`, `set-placement`, `fit-foreground` and `--layer foreground` are removed. Storage and pipeline: `SavedForeground`, `MosaicProject.foreground`/`.composition`, `CompositionSpec` and the 2D foreground, layer, control-point and terrain feature modules are deleted (about 4,800 lines with their tests, the Phase 4B benchmark tool and the terrain step of the Phase 9 history tool). A manifest with a `foreground` or `composition` object loads in Sky + Ground mode without them and carries a notice (`MosaicProject.load_notes`), which the CLI prints and the desktop shows on open. [ADR-0040](docs/adr/0040-retire-2d-foreground-path.md).
- **Checked:** New migration tests (legacy version 8 manifest, CLI notice, desktop open, unchanged manifests save byte for byte). Review findings confirmed and fixed: stale load notes after saving a migrated project; a leftover `project.composition` in *Use Preview Grid* found by mypy. One reviewer finding (an unused CLI helper) was wrong: `auto-masks` uses it. Both S5 branches merged on `sg-s5` (`82859f4`): full suite (`python -m pytest`, without the 33 min `test_real_composition.py`) 830 passed, 18 skipped; Ruff clean; mypy 26 errors, unchanged. Not packaged.
- **Next:** Owner approval to merge `sg-s5` into `main`; then the S5 beta (beta 46, with the halo fix and the first composition rebuilding the decode cache once) for the owner's check.

### 2026-12-07 - S5 merged

- **Changed:** `sg-s5` (ground gain solve and 2D path retirement) is merged into `main` (`18999c2`, owner approval).
- **Checked:** No code change since the `sg-s5` full suite run (830 passed, 18 skipped).
- **Next:** Beta 0.1.0b46 for the owner's check of the ground tone, the halo fix and the removed 2D menus.

### 2026-12-07 - R6a design approved

- **Changed:** R6 split into R6a (guided workflow) and R6b (manual control points, lens groups) in the [reorientation plan](docs/core_base_update.md#r6a--guided-workflow). Owner-approved [R6a design](docs/superpowers/specs/2026-12-07-r6a-guided-workflow-design.md): automatic plate solve after import, missing-information dialog, Align highlight, composition default, preview side panel with projection and light settings, one export dialog, status column, CLI flow. Owner decision: a projection change with a fixed grid keeps center and scale by default, with a setting to turn Auto Frame back on. [ADR-0041](docs/adr/0041-shared-workflow-state.md) records the shared Qt-free workflow state. [Implementation plan](docs/superpowers/plans/2026-12-07-r6a-guided-workflow.md).
- **Checked:** Survey of the current flow from source: about eight required desktop actions after Add Panels in Sky + Ground; the owner confirmed the same friction points.
- **Next:** Task 1 (workflow state, lead), then Tasks 2–6 with agy-team on branch `r6a`. Beta 46 (S5) still not built.

### 2026-12-07 - R6a Tasks 1 and 2

- **Changed:** Branch `r6a`. Task 1 (lead): Qt-free `pipeline/workflow.py` (workflow state, per-panel status texts, panels to solve). Task 2 (agy-team): after Add Panels the desktop plate solves sky panels with known optics, asks once for missing optics or solver setup in `SolveInfoDialog` (grouped by camera), highlights Align (primary style and tooltip; the status line keeps operation reports), and opens the preview after a successful Align; Plate Solve moved to the *More* menu. Lead: `reprojected_grid` for the projection-change setting; the composition now frames like the sky preview (`_layer_sets` passes the project's auto frame flag and locks; an anchored Sky + Ground project with automatic framing used the default 1024² grid before). agy-team runner: a check timeout now kills the whole process tree (a modal dialog in a new test had blocked a check for 11 hours). Test modals (`SolveInfoDialog`, `QMessageBox`) fail fast in `tests/integration/conftest.py`.
- **Checked:** Targeted desktop and workflow tests: 50 + 48 passed; workflow state 18, composition frame and export 17, reprojected grid 2; ruff clean. Reviewer verdict `changes`, two findings open: (medium) no test for the sky-layer preview after a failed ground stage with a usable sky result (`project_window.py` ~L2131); (low) `_finish_align` starts a preview while the window is closing and does not check that any ground panel was placed (~L2130). Full suite not run yet.
- **Next:** Fix the two review findings; Task 3 (status column, composition default; brief ready), Task 4 (preview side panel), Task 5 (one export dialog), Task 6 (CLI flow; brief ready), Task 7 (acceptance). Plan: [R6a plan](docs/superpowers/plans/2026-12-07-r6a-guided-workflow.md).

### 2026-12-08 - R6a Tasks 3 to 7 complete

- **Changed:** Branch `r6a`. Task 3: panel Status column; a Sky + Ground project opens on the *Composition* layer once a ground panel is placed. Task 4: preview side panel with projection and light settings (400 ms automatic refresh), removed from Mosaic Settings, which now locks only center, size, scale and crop. Task 5: one export dialog with destination field, *Browse…* and **Export** ("export what you see"). Task 6: `project create` without a grid and with `--mode sky-ground`, `project set-optics`, and `astromosaic mosaic <project> -o <out>` running masks → solve → align → export (composition when ground is placed, else sky with the reason), saving `<stem>.flow.astromosaic`. Lead fixes: the composition frames like the sky preview, and an automatic grid in a relative (unanchored) frame fits the native scale instead of the 2″/px project default, which had made the photo TIFF exceed the output byte limit (`d19b157`). agy-team: the reviewer is now Neon High with one verification round (pytest, ruff or mypy); the runner kills the whole check process tree on timeout; test modals fail fast.
- **Checked:** New acceptance test `test_five_actions.py`: from an empty Sky + Ground project, Add → Align → Export → dialog Export yields the composition file in four user actions (solve and preview start by themselves). Real data, `pano16-denoise` (`create --mode sky-ground`, `set-photo linear-srgb`, `mosaic`): masks for 5 panels, ASTAP 0 of 5 solved (as in earlier runs of this 24 mm set), 5 of 5 placed unanchored, composition 15405 × 8593 RGBA UInt16 in 412 s in total. The desktop window opened the saved flow project on *Composition* by itself; preview 28 s, export 49 s; the desktop export matches the CLI file pixel for pixel (alpha equal, max difference 0). Full suite 911 passed, 18 skipped; ruff clean; mypy 21 errors (26 on `main`; the R6a test files are clean).
- **Related:** [Q-063](questions_open_topics.md#q-063---r6a-guided-workflow-open-items) (failed-solve time, photo profile not asked, a low review item), [R6a plan](docs/superpowers/plans/2026-12-07-r6a-guided-workflow.md).
- **Next:** Owner review and approval to merge `r6a` into `main`; then beta 46 via `windows-beta-handoff`.

### 2026-12-08 - Basic CI workflow

- **Changed:** Branch `claude/project-thread-azegvm`. Added `.github/workflows/ci.yml`: on pushes to `main`, pull requests and manual runs, a Ruff job (`poetry check --lock`, `ruff check src tests`) and a test job on Ubuntu with Python 3.13 (`poetry install --with dev --extras desktop`, Qt system libraries, `QT_QPA_PLATFORM=offscreen`, `python -m pytest`). OpenGL tests skip without `ASTROMOSAIC_TEST_OPENGL=1`. `ruff format --check` is left out because 55 files are not formatted yet.
- **Checked:** On Linux with Python 3.13 and the same settings: 785 passed, 64 skipped; `ruff check` clean; `poetry check --lock` passes. The workflow itself has not run on GitHub yet.
- **Next:** Owner approval to push and open a PR; consider a Windows job and `ruff format` later.

### 2026-12-08 - Windows distribution review (Q-005)

- **Changed:** Reviewed the local beta 45 native inventory. `packaging/build-windows.ps1` excludes `tkinter`, removes OpenCV's `opencv_videoio_ffmpeg*.dll` (LGPL FFmpeg, unused) and fails if these files remain. `packaging/write-windows-notices.py` adds a Microsoft Visual C++ runtime file list (app-local, owner decision 2026-12-08) and LGPL Qt source links to `THIRD_PARTY_NOTICES.md`. Release guide and Q-005 updated.
- **Checked:** The notice sections render from the beta 45 `native-files.txt` (11 runtime DLLs). Ruff check and format pass on the changed script. No Windows build was run. Added the clean-machine procedure to docs/phase-3f.md.
- **Next:** Build a beta on Windows, run the packaged CLI and desktop checks (resampling uses OpenCV), confirm the FFmpeg DLL and Tcl/Tk are gone. Then run the clean-machine check (docs/phase-3f.md) from a pushed tag.

### 2026-12-09 - Beta 46 packaging check of PR 2 (local, branch `pr2-verify`)

- **Changed:** Local branch `pr2-verify` (worktree `C:\Software\AstroMosaic_pr2`) is `r6a` (`5fa7616`) merged with `claude/project-thread-ccqwq5` (`e0a63c4`, PR 2). Version `0.1.0b46` (`80942ac`); bundles `dist/AstroMosaic-0.1.0b46-windows-x64` and `dist/astromosaic-cli-0.1.0b46-windows-x64` built from `80942ac` with `poetry.lock`. The fix to [`check-windows-cli.py`](packaging/check-windows-cli.py), which compared FITS rows in stored (bottom-up) order since Q-052 and also failed on beta 45, is on PR 2.
- **Checked:** Neither bundle has `opencv_videoio_ffmpeg*.dll`, `_tkinter.pyd`, `tcl86t.dll` or `tk86t.dll` (beta 45 had the FFmpeg DLL and Tcl/Tk); the desktop is 358 MB against 395 MB. The desktop notices have the *Microsoft Visual C++ runtime* (11 DLLs) and *Source for LGPL components* (Qt 6.12.0) sections; the CLI notices have the runtime section and no Qt. CLI `--version` 0.1.0b46 and the packaged CLI check pass. OpenCV resampling in the package: `project export-photo` of `s4_sg` wrote the sky (3640 x 1085, 23.6 s) and the composition with alpha (27.1 s). Desktop title `AstroMosaic 0.1.0b46 (Beta)`. The packaged desktop check is stale ([Q-064](questions_open_topics.md#q-064---packaged-desktop-check-drives-the-removed-2d-foreground-workflow)); it passed CPU and OpenGL (RTX 4070, GPU scene active) on `12db722` with the PR 2 packaging files and the same lock. Neon review approved the packaging diff with two low findings; the CLI notices named the PySide6 and Shiboken wheels as runtime sources although the CLI has no Qt (wording fixed in `9466ed1`, after the beta 46 build).
- **Not checked:** Hand interaction with the beta 46 desktop (control not approved; one monitor connected); the packaged desktop check on beta 46 itself.
- **Next:** Rewrite the desktop check (Q-064). Owner hand check of beta 46. Clean-machine check from a pushed tag.

### 2026-12-09 - R6a closed, R6b implemented

- **Changed:** Owner instruction (2026-12-09): finish the plan without further questions, on the lead's recommendations. Branch `claude/project-thread-po4skt` (from `r6a`, cloud session). R6a: the guided-workflow test now stops background jobs before closing the window (the full suite had aborted there); the overlap-highlight test regrabs the canvas when the first grab after show carries the side panel's pending resize; `solve_project_selection` counts progress from its own outcomes (Q-063 item 3). R6b, lead-designed ([spec](docs/superpowers/specs/2026-12-09-r6b-control-points-design.md), [ADR-0042](docs/adr/0042-manual-control-points.md)): `alignment/control_points.py` stores point pairs per panel pair and layer (manifest version 19, with per-panel `lens_group`). Align uses them only for a pair whose automatic match is rejected: sky points snap to detected stars (12 px, corner-scaled), the rotation is fitted from at least two pairs, every pair must agree within 25 px, and the guided star match adds stars at 25-3 px; ground pairs (at least three) join the feature lists and are always tried. Manual links are marked `manual` in the Align report and stay out of the group lens fit. Named lens groups override the automatic grouping. CLI `project set-control-points`, `project control-points`, `project set-lens-group`. Desktop *More → Control Points…* (768 px panel views, wheel zoom, right-drag pan, dialog undo) and *More → Lens Groups…*, one project undo step each; removing a panel renumbers the pairs. User guide and README describe the nightscape flow, control points and lens groups; obsolete foreground menu text removed.
- **Checked:** Linux cloud run (offscreen Qt): full suite 903 passed, 39 skipped; Ruff clean; mypy 22 errors, all present before. New tests: three star pairs recover a rejected sky link within 0.05° with more than three inliers; a wrong click rejects the pair; `link_panels` uses points only for rejected pairs; lens group names; three ground points place a pair without shared texture; manifest 19 round trip and version check; CLI; desktop editors with undo and redo. agy (Neon) is not reachable from the cloud session, so no reviewer pass. Not checked: real data and the Windows package.
- **Next:** R7 on the owner workstation: R6b real-data check (one `pano16-denoise` panel with a reduced mask recovered with ≤ 3 star pairs), regression run on `pano16-denoise`, `pano16`, `panaroma1`, Q-063 item 1 measurement, packaged beta 46 with `windows-beta-handoff`; then the 0.1.0 release records after Q-005 and the clean-machine check.

### 2026-12-09 - R7 workstation checks and beta 47

- **Changed:** Local branch `r7-check` from `origin/claude/project-thread-po4skt` (`d786bd4`, R6a plus R6b); `98e07af` sets version 0.1.0b47. Beta 46 already exists in `dist/` from `80942ac` (the PR 2 packaging check, not on this branch), so this beta is 47.
- **Checked (source):** Windows full suite 923 passed, 18 skipped (557 s); Ruff clean; mypy 21 errors, the same 21 on `r6a` (none in R6b files). R6b real data, `pano16-denoise` (`create --mode sky-ground`, `set-photo linear-srgb`, `align --save`): all 5 panels linked, 5 links accepted, P95 0.56 px. A label mask keeping sky in panel 2 only at x 5400-7300 (25.8 % sky, only the overlap with panel 1, away from panels 3 and 4) left panel 2 unlinked (1-2: 24 inliers, 42 needed; 2-3, 2-4, 2-5 rejected). Three star pairs for panels 1-2 from the saved star lists, `(4652.55, 1291.55)-(7271.38, 1245.11)`, `(3056.28, 3067.97)-(5862.56, 3641.54)`, `(3894.92, 2443.10)-(6671.05, 2776.80)`, recovered it: link reason `manual`, 12 inliers (3 manual plus 9 guided), link residual P50/P95 1.41/25.5 px before adjustment; after adjustment the 1-2 edge kept 8 of 12 at P50/P95 0.37/0.71 px, overall P95 0.615 px, 5 of 5 placed. Panel 2 sits 87″ (about 2.1 px) from its unmasked pose. Note: `set-control-points` replaces a pair's points, so all points go in one call with repeated `--point`. Regression `astromosaic mosaic <project> -o <out> --progress` with ASTAP (`astap_cli.exe`, D05): 407 s in total; ASTAP 0 of 5 solved; the solve phase ran from about 17 s to 337 s, about 320 s or 79 % (Q-063 item 1). `--progress` prints nothing during the solve, only the mask, align and export render counts. Without `--astap` the flow stops at `complete-optics` with "No plate-solve setup".
- **Checked (package):** Built from a clean worktree of `98e07af` with `poetry.lock` (`.tooling/desktop-0.1.0b47/release`; `poetry check --lock` passed). `dist/AstroMosaic-0.1.0b47-windows-x64/AstroMosaic.exe` SHA-256 `BEF74C1791D14814C044F5881BDEB846568D4C16F7BAEF22CF1A42D3AB77D39D`, `dist/astromosaic-cli-0.1.0b47-windows-x64/astromosaic-cli.exe` SHA-256 `A6487D9918B38A223C495964B28F270AD18E9DB1CC5A20DA910D221AD4AE1AEB`, build start 2026-12-09T09:39:59+03:00, both re-verified against `BUILD-INFO.json`. CLI `--version` 0.1.0b47; packaged `set-control-points` and `align` reproduced the manual 1-2 link exactly (12 inliers, P95 0.615 px); `set-lens-group` and `control-points` listing work. Desktop title `pk3.astromosaic — AstroMosaic 0.1.0b47 (Beta)`; through Windows UI Automation, *More → Control Points…* opened the pair chooser and the editor with the three saved pairs on their stars, and *More → Lens Groups…* listed the five panels with panel 5 in `wide24`; cancelling left the project clean. Not checked: clicking new points, Remove Pair, Undo/Redo and OK in the packaged editors (screen-control approval not answered); no second monitor connected. Running `build-windows.ps1` with `*>` redirection fails at PyInstaller's first stderr line (`$ErrorActionPreference = 'Stop'`); run it in a child `powershell -File` instead.
- **Next:** Q-063: decide the wide-lens solve budget (solve is about 79 % of the flow time) and add solve progress to `--progress`; owner check of the packaged editors by hand; merge PR 4; 0.1.0 release records after Q-005 and the clean-machine check.

### 2026-12-09 - R7 follow-ups from the workstation run

- **Changed:** Branch `claude/project-thread-po4skt` (fast-forwarded to `r7-check`). `mosaic <project> --progress` prints plate solve progress per panel. Q-063 item 1, lead decision: the flow gives each solve 30 s instead of the 120 s default when every panel to solve has a focal length under 35 mm (an explicit budget is kept). `project set-control-points --add` keeps the pair's saved points; without it the call replaces them, as the workstation run found.
- **Checked:** Linux: CLI flow, solve progress and control point tests pass; Ruff clean; mypy unchanged.
- **Next:** Merge PR #4 into `main`; the 0.1.0 release records after Q-005 and the clean-machine check.
### 2026-12-09 - Desktop package check rewritten for the R6 desktop (Q-064)

- **Changed:** Branch `claude/project-thread-4yblov` (the R6 line merged with PR 2). [`packaging/check-windows-desktop.py`](packaging/check-windows-desktop.py) no longer uses the removed 2D foreground workflow. It drives a Simple sky project (open, relink, failed save keeps the manifest, preview, the one-step export dialog for FITS, TIFF and XISF compared with an independent render, cancel and retry, ZEA from the preview side panel, an XISF input, bands), a Sky + Ground project (Align with the real ground stage; the sky stage returns the fixture's known alignment; automatic Composition preview; export with the alpha raster), the command panel (CLI exports match the desktop files byte for byte for sky and composition), solver settings and the optional plate solve fixtures. Unexpected modal dialogs fail the check. New `--in-process` mode runs it from a source checkout.
- **Checked:** `--in-process` on CPU (Linux, offscreen, source): all checks pass. Ruff check and format clean. mypy: the four findings the old script also had.
- **Not checked:** A frozen bundle, OpenGL, and `--solve-fixtures` (Windows only).
- **Next:** Build the desktop check executable with the next beta and run CPU and OpenGL; close Q-064.

### 2026-12-09 - 0.1.0 release candidate

- **Changed:** Branch `claude/project-thread-c6doev`: `main` with PR 2 (packaging notices), PR 4 (R6a, R6b, R7 follow-ups) and PR 3 (desktop package check) merged in that order; journal conflicts kept both sides, and duplicated Q-063 and Q-064 text removed. Owner decision (2026-12-08): first full release, version `0.1.0` (not 1.0.0, because the manifest still changes). `pyproject.toml` is `0.1.0`; the desktop title drops "(Beta)" for non-beta versions. Draft [release notes](docs/releases/0.1.0.md).
- **Checked:** Linux, Python 3.13, offscreen Qt, `.[desktop,gaia]` plus the dev group: `poetry check --lock` passes; Ruff clean; `python -m astromosaic --version` reports 0.1.0; full suite 904 passed, 39 skipped; `packaging/check-windows-desktop.py --in-process` passed on CPU (needs the `gaia` extra, otherwise the solver settings step fails). Not checked: Windows build of this commit, OpenGL, clean machine.
- **Next:** Merge PRs 2, 4 and 3 (or this branch) into `main`; Windows build of `0.1.0` from a clean checkout with the packaged CLI and desktop checks; Q-005 closure (Little CMS and native source match); clean-machine check (docs/phase-3f.md); then tag `v0.1.0`, ZIPs, `SHA256SUMS.txt` and the GitHub release.

### 2026-12-09 - 0.1.0 Windows release candidate build

- **Changed:** Owner workstation, clean worktree `.tooling/desktop-0.1.0/release` of `7931fffb0aec73267ac42ccf5ef69ff2b05a85ef` (PR 5 head), `poetry.lock`, CPython 3.13.18 (python-build-standalone). `dist/AstroMosaic-0.1.0-windows-x64/AstroMosaic.exe` SHA-256 `5B51CF7134B7F79337D9D2FDA41ECFCDAC1141FF0B033581C43C8813B1222E40`; `dist/astromosaic-cli-0.1.0-windows-x64/astromosaic-cli.exe` SHA-256 `88F963ADC93AE18A83140DBA0B4340C5406C5FCCB554C56312D42F749FD65106`; both match `BUILD-INFO.json` (build time 2026-12-09, +03:00). Candidate ZIPs: desktop `69C315791982292EA9A7B5E3606BC782BEF592DEE25F387BE53C7A3F64122243`, CLI `66822A39545A71768973AE22ABCD2D44AD6CDF15A726B0CA6D9A23421D68DDE2`. Not public: the release ZIPs are rebuilt from tag `v0.1.0`.
- **Checked:** `poetry check --lock`; CLI `--version` 0.1.0; `check-windows-cli.py` passed; rewritten `check-windows-desktop.py` passed on CPU and OpenGL (RTX 4070, GPU scene active; plate solve step not run, no fixtures), which closes the Q-064 run; title `Untitled — AstroMosaic 0.1.0`; no FFmpeg plugin or Tcl/Tk; desktop notices have the Visual C++ runtime and LGPL Qt sections, the CLI the runtime section only. Windows Sandbox is not enabled on the workstation; the hypervisor runs, so it can be enabled (admin, restart).
- **Next:** Q-005 closure; owner enables Windows Sandbox for the clean-machine check (docs/phase-3f.md); merge PR 5; tag `v0.1.0` and publish.

### 2026-12-09 - Neon review fixes and 0.1.0 rebuild

- **Changed:** The Neon review of the release branch (vs `main`) found seven real defects; all are fixed. `5ff413f` (lead): Mosaic settings saved TAN with ZEA-sized framing when Auto Frame was turned off. `227e0b3`, `0f481df`, `db7fd61` (agy-team plus owner workstation): mixed camera rows in the solve information dialog, auto-solve only for newly added panels and only once, `_skipped_solves` keyed by source path, Skip refreshes the status, control point Redo and the 20-pair limit, a caught control point save error, manual ground features written back only for accepted links. `52cfcb2` (lead): CI segfaulted when a worker thread ran the cyclic garbage collector and destroyed GUI-thread Qt objects; the desktop and the tests now collect on the GUI thread only (`ui/main_thread_gc.py`).
- **Checked:** Full suite 911 passed, 39 skipped (Windows source); Ruff clean; CI green on `52cfcb2`. Rebuilt 0.1.0 from `8836b660684ca6956dbb0eefb894ce5e086ecc1d` with `poetry.lock`: desktop launcher `E3F76755BA254096D31FFB4343C3CB8DB1B08F2B7721798FC74C0E8DF05B3507`, CLI `CB191A09B70C1E773129630871601500E8EF86F555646488A3551E58056157B1`; packaged CLI check and desktop check on CPU and OpenGL passed; title `AstroMosaic 0.1.0`; no FFmpeg or Tcl/Tk; notices present. The `7931fff` candidate moved to `dist/superseded-0.1.0-7931fff/`. The packaged checks do not exercise the UI fixes; source tests cover them.
- **Next:** Clean-machine check after the owner enables Windows Sandbox; merge PR 5; tag `v0.1.0`; publish.

### 2026-12-09 - Release 0.1.0

- **Changed:** PR 5 (release branch with PRs 2, 4 and 3 and the review fixes) merged into `main` as `32ddaa86c8fe27d3fe1e2937cc80df46394a235d`, version 0.1.0. Final release notes in [docs/releases/0.1.0.md](docs/releases/0.1.0.md).
- **Checked:** Built from a clean worktree of `32ddaa8` with `poetry.lock` (2026-12-09T21:43:13+03:00). The desktop launcher SHA-256 is `DF5C58B63ADE8C96736BD526F333489AEBC706E17F6BD2FF3E39703313F6589C` and the console launcher SHA-256 is `7EA0F24E70BCDDCC8D881BC750C7F50CC3C668DE8C1920D55CCB7FA0419D80D8`; both match `BUILD-INFO.json`. The packaged CLI check and the desktop check passed on CPU and OpenGL, and the title is `AstroMosaic 0.1.0`. The clean-machine check passed in Windows Sandbox ([result](docs/phase-3f.md#010-clean-machine-result)). ZIP and source SHA-256 values are in the GitHub release's `SHA256SUMS.txt`.
- **Next:** Publish tag `v0.1.0` and the GitHub release from the owner workstation, because the cloud session may not create tags or releases. Open items after release: a hand check of the packaged Control Points editor, Q-063 item 2, Q-061.

### 2026-12-11 - Clean-machine recheck of the published 0.1.0

- **Changed:** Records only, plus a Smart App Control note in the user guide. The published `v0.1.0` ZIPs were checked again in Windows Sandbox on the owner workstation; result added to [phase 3F](docs/phase-3f.md#010-published-release-recheck-2026-12-11-blocked-by-smart-app-control) and Q-065 opened.
- **Checked:** Both ZIPs match the release `SHA256SUMS.txt`. The owner's browser download carries `ZoneId=3`. The sandbox (Windows 11 Enterprise 24H2, build 26100.10248) has no Python and no Visual C++ runtime. Smart App Control is on in the sandbox and blocked every launcher (Code Integrity events 3033, 3077 and 3118) with vGPU and networking disabled, with networking only, and in the default configuration. No CLI command, export, desktop title or probe ran, so no sandbox-to-host comparison was possible; host reference exports from the v0.1.0 console package cover 4,224 pixels.
- **Rerun:** A rerun with Smart App Control off was not possible: the Windows Security app does not open inside the sandbox, and the scripted change was not run.
- **Next:** Windows code signing through SignPath Foundation or Azure Trusted Signing (Q-065); until then, the release notes and user guide say that Smart App Control blocks the unsigned builds. Rerun the clean-machine check on the first signed build with vGPU disabled.

### 2026-12-11 - Desktop UI/UX redesign on branch `ui-redesign`

- **Changed:** Created branch `ui-redesign` from `main` (`55e5284`) and redesigned the PySide6 desktop UI layer without changing any numerical, pipeline, or CLI logic. Replaced raw palette styling in `ui/appearance.py` with role-based astronomy dark (`#0f1117` / `#161b22` / `#4cc9b8`) and light theme tokens across all Qt controls; added reusable `CollapsibleSection`, `WorkflowStepper`, `EmptyProjectCard`, and `SidebarSummary` components in `ui/widgets.py`; redesigned `ui/project_window.py` with a branded sidebar summary, 3-step workflow stepper, onboarding card for empty projects, labeled toolbars, and a consolidated Preview layout that eliminates duplicate Export/Settings buttons and maximizes canvas space; upgraded `ui/preview_settings_panel.py` with summary badges and instant debounce feedback; added header tooltips, semantic status colors, empty-table guidance, and an `Essential` column preset in `ui/panel_table.py`; and applied consistent spacing, tooltips, theme-aware colors, and progressive disclosure across `ui/project_settings.py`, `ui/export_review.py`, `ui/plate_solve_settings.py`, `ui/solve_info_dialog.py`, `ui/mask_editor.py`, `ui/control_points_dialog.py`, `ui/panel_links.py`, `ui/plate_solve_details.py`, `ui/layer_view.py`, `ui/sky_viewport.py`, `ui/preview_rulers.py`, and `ui/command_panel.py`. Added focused coverage in `tests/integration/test_ui_redesign.py`.
- **Checked (source):** `poetry check --lock` clean; `ruff check` clean; `mypy --strict` clean across all 34 UI and new test files. Full desktop/UI integration suite (`25` test modules, offscreen Qt): 140 passed, 3 skipped, 4 initial regressions (heading scale ratio, progress bar minimum height, `PanelSettings` attachment visibility, `PlateSolveSettings` tab order) fixed and re-verified (`18 passed` across the 5 affected test modules including `test_ui_redesign.py`). Not checked: live interactive Windows desktop/OpenGL inspection and packaged Windows build.
- **Next:** Owner visual review of the redesigned desktop from source (`poetry run python -m astromosaic.ui`), optional adjustments based on feedback, then merge `ui-redesign` into `main` (and build a new Windows package if a packaged handoff is requested).

### 2026-12-11 - Studio UI iteration on branch `ui-redesign`

- **Changed:** Iterated on `ui-redesign` after owner review: replaced the vertical left sidebar with a single horizontal top workspace header bar (`Panels | Preview`, workflow stepper, and project status badge) to reclaim 100% window width; recorded the future Nightscape vs. Deep-Sky adaptive UI mode as [Q-066](questions_open_topics.md#q-066---adaptive-interface-modes-for-nightscape-vs-deep-sky-workflows); eliminated modal popup chains by adding an inline `PanelInspector` (`ui/panel_inspector.py`) beside the panel table and embedding `MaskEditorView` and `ControlPointsView` as full-canvas inline workspace modes inside `ProjectWindow.pages` (with in-header pair/layer switching); added a translucent floating canvas toolbar (`Fit View`, `1:1`, detail scale, zoom, renderer) and unified `Overlays` popover menu in `ui/sky_viewport.py`; built theme-tinted vector icons (`ui/icons.py`), `ToggleSwitch`, visual `ProjectionCardPicker`, and a live `StretchHistogram` (`ui/widgets.py`, `ui/preview_settings_panel.py`); upgraded `ExportReview` with a live mosaic preview thumbnail, estimated uncompressed file size, and segmented format cards, plus a post-export `Open Folder` status bar button; added `Ctrl+\`` shortcut and compact `Console` toggle for the command panel.
- **Checked (source):** `poetry check --lock` clean; `ruff check` clean; `mypy --strict` clean across all 35 UI files and `tests/integration/test_ui_redesign.py`. Full 25-module desktop/UI integration suite (offscreen Qt): 143 passed, 3 skipped (OpenGL opt-in), 2 initial regressions (`resolution_box` visibility moved into floating bar; inline mask editor redo guard in `test_desktop_project_history.py`) fixed and re-verified (`8 passed` across `test_desktop_project_history.py`, `test_preview_resolution.py`, and `test_ui_redesign.py`). Not checked: live Windows desktop/OpenGL visual inspection and packaged Windows build.
- **Next:** Owner visual review of the updated studio UI from source (`poetry run python -m astromosaic.ui`), then merge `ui-redesign` into `main` (and build a new Windows package if requested).

### 2026-12-11 - Studio UI visual polish after owner screenshot review

- **Changed:** Fixed header, inspector, and status-bar polish defects spotted in owner screenshot review and real-font offscreen captures on `ui-redesign`: computed exact `_WorkspaceNavigation.sizeHint()` from `sizeHintForIndex` with `setAutoScroll(False)` so both `Panels` and `Preview` tabs remain visible side-by-side without horizontal scrolling; switched `WorkflowStepper` to compact `Maximum` sizing centered between stretches; tinted primary action icons (`ProjectWindow`, `PanelInspector`, `ExportReview`) with `theme_tokens().accent_text` for crisp contrast on teal primary buttons; changed the pre-alignment `"Ready to align"` header badge from green (`done`) to teal (`active`); overrode `_ProjectionTile.sizeHint()` and slightly widened `PanelInspector` / `PreviewSettingsPanel` so the 4-column projection grid and inspector fields never clip horizontally; escaped `&` as `&&` in `CollapsibleSection` headers and `Attachments & Profile…` so Qt does not render mnemonic underscores; kept Panels action buttons left-aligned when wrapped (`addStretch(1)`) and switched the bottom status bar to a clean `QHBoxLayout` so the status text stays single-line while `Console` remains compact on the right. Added a regression check in `tests/integration/test_ui_redesign.py` for side-by-side workspace tab visibility.
- **Checked (source):** Visual verification with offscreen Segoe UI captures (`panels_view.png`, `preview_view.png`), `ruff check` clean, `mypy --strict` clean across all 36 UI/test files, and targeted UI integration tests (`32 passed` across `test_ui_redesign.py`, `test_panel_table.py`, `test_export_dialog.py`, `test_preview_settings_panel.py`, `test_desktop_commands.py`, `test_desktop_workspace_restore.py`). Not checked: live interactive Windows desktop/OpenGL session and packaged Windows build.
- **Next:** Owner re-check of the polished UI from source (`poetry run python -m astromosaic.ui`), then merge `ui-redesign` into `main` (and build a new Windows package if requested).

### 2026-12-11 - Full-height resizable Panel Inspector dock and header ThemeSwitch on `ui-redesign`

- **Changed:** Moved the top workspace header into a full-width `TopDockWidgetArea` dock (`_header_dock`) and moved `PanelInspector` into a full-height resizable `RightDockWidgetArea` dock (`panel_inspector_dock`, `264–540 px`) with `BottomRightCorner` assigned to `RightDockWidgetArea` so `Command Panel` (`BottomDockWidgetArea`) spans only under the Panels table and stops cleanly beside `PanelInspector`, while `panel_inspector_dock` hides automatically outside the Panels page. Added a moon/sun `ThemeSwitch` pill (`ui/widgets.py`) at the far top-right of `#workspaceHeader` synchronized bidirectionally with `View -> Theme` and `QSettings("appearance/theme")`, and added hoverable `QMainWindow::separator` styling in `ui/appearance.py`. Added integration assertions in `tests/integration/test_ui_redesign.py`.
- **Checked (source):** Visual verification with offscreen Segoe UI captures (`panels_with_console.png`, `panels_light.png`), `ruff check` clean, `mypy --strict` clean across all 36 UI/test files, and targeted UI integration tests (`13 passed` across `test_ui_redesign.py`, `test_panel_table.py`, `test_desktop_commands.py`, `test_desktop_workspace_restore.py`). Not checked: live interactive Windows desktop/OpenGL session and packaged Windows build.
- **Next:** Owner visual review from source (`poetry run python -m astromosaic.ui`), then merge `ui-redesign` into `main` (and build a new Windows package if requested).

### 2026-12-11 - Code-review fixes (0.1.0..ui-redesign review, hard findings)

- **Changed:** From `docs/code-review-2026-12-11-from-32ddaa8.md`: `PanelInspector._commit_optics` keeps asymmetric pixel pitch when the pitch field is untouched and flags/restores invalid input instead of swallowing `ValueError`; `cli/flow.py` no longer forces `auto_frame_preview=True`, so a saved grid is respected; inline Control Points keeps canvas order equal to the header selectors, and switching pair/layer with unsaved points asks Apply/Discard/Cancel; histogram binning moved to `display.luma_histogram_bins`. Not addressed (judgement/spec gaps): `project_window.py` size smells, panel context-menu Control Points entry, status-line guidance and solve-failed tooltip reason, CLI `mosaic` mode detection, preview-bar placement vs R6a §6.4, missing ui-redesign spec/ADR.
- **Checked (source):** `pytest tests/test_display.py tests/integration/test_ui_redesign.py test_cli_flow.py test_desktop_control_points.py`: 30 passed; `ruff check src tests` clean. Full suite, mypy and reviewer pass not run; `ruff format --check` fails on files that were already unformatted before this change.
- **Next:** Decide on the remaining review items (spec gaps) and run the full suite at phase end.

### 2026-12-11 - Code-review spec gaps: context menu, solve-failed tooltip, CLI mode detection

- **Changed:** Control Points added to the panel context menu; Status tooltip for "Solve failed" shows the failure detail; CLI `mosaic` flow now estimates masks and detects mode for `simple` projects (R6a §6.7). Still open from the review: status-line "Next: Align" text and reopen link, preview-bar placement vs R6a §6.4 (ui-redesign choice), ui-redesign spec/ADR, `project_window.py` size smell.
- **Checked (source):** 34 passed across test_cli_flow, test_panel_table, test_ui_redesign, test_desktop_control_points; `ruff check` clean; agy review approved. Full suite and mypy not run.
- **Next:** Owner decision on §6.4 deviation and ui-redesign ADR.

### 2026-12-12 - Code-review follow-up: status line guidance and duplicated UI code

- **Changed:** `56ebb2a` (agy-team): R6a §6.2 status line says "Next: Align" when the automatic solve chain highlights Align, and a status-line link reopens Complete Plate Solve Info; accepting it after a Skip resumes the automatic solve, and manual Plate Solve keeps its own result message. `0aa247a` (agy-team): one public `repolish` helper, one `SKY_PROJECTION_CHOICES` table for the projection cards and the preview combo, one `add_path_row` for both plate solve dialogs; no visible change.
- **Checked (source):** 17 passed across test_guided_workflow, test_desktop_plate_solve, test_five_actions; 35 passed across test_ui_redesign, test_guided_workflow, test_preview_settings_panel plus 12 passed, 3 skipped for solve info, plate solve settings and the new helper tests; Ruff and scoped mypy clean; agy review approved both (first run blocked on two real defects, fixed). Full suite not run.
- **Still open from the review:** owner decision on the R6a §6.4 preview-bar deviation and a ui-redesign spec/ADR; smells Feature Envy (`PreviewSettingsPanel.bind_viewport`), Middle Man (`ControlPointsDialog`, `MaskEditor`) and the `project_window.py` size.
- **Next:** Owner decision on §6.4; then the remaining smells.

### 2026-12-12 - Code-review smells: viewport interface, editor wrappers, window split deferred

- **Changed:** `ebee834`: `PreviewSettingsPanel` binds through a `SkyViewport` interface (`display_controls()`, setters, `display_controls_changed`) instead of the viewport's widgets; this also fixes the panel's tone choice staying hidden for photo frames while the viewport bar is hidden. `7a40945` and this commit: the unused `MaskEditor` and `ControlPointsDialog` modal wrappers, their `inline=False` branches and `MaskEditorView.windowTitle()` are removed (the R6b spec's "dialog" wording now means the inline studio). Test fix: `test_mask_draft_history_and_external_wcs_restoration` waits for the WCS check job before reading the WCS cell (it failed under full-suite load).
- **Recorded:** [Q-067](questions_open_topics.md#q-067---preview-display-controls-viewport-bar-r6a-64-or-side-panel-ui-redesign) (owner decision on the R6a §6.4 preview-bar placement) and [Q-068](questions_open_topics.md#q-068---split-projectwindow-project_windowpy-about-4360-lines) (`ProjectWindow` split deferred: the inline editors use about 15 window members, so a narrow host protocol comes first).
- **Checked (source):** Full suite: 951 passed, 18 skipped, 1 failed (`test_mask_cell_shows_the_preview_and_opens_the_editor`, which read the removed `windowTitle()`); after the fix that file and the history file pass (35 passed). Ruff clean; scoped mypy clean. The 2026-12-11 review list is closed apart from Q-067 and Q-068.
- **Next:** Owner decision on Q-067.

### 2026-12-12 - Decode cache without a full-resolution level, faster pyramid build

- **Changed:** The owner reported slow previews after Align. Cause: building the decode cache (about 29 of 37 s on a cold `pano16-denoise` sky preview), and an owner cache full at its 20 GiB limit (about 600 MB per 36 MP panel), so entries were evicted and rebuilt. Cache schema 2 stores only the 2x to 16x levels (about 150 MB per panel). The 2x level is reduced straight from the source strips, and 2 x 2 averaging uses strided adds instead of a reshape sum (3.7x faster, same result). Full-resolution reads (detail windows, tonal star cutouts) go to the original file under the source lock; reduced reads are budgeted by level size. `trim` removes entries of other schemas but keeps the `tonal` store. The GPU scene's finest level is now 2x; native detail comes from the CPU detail job.
- **Checked (source):** `pano16-denoise` sky preview, A/B with separate caches: cold 32.1 s to 16.3 s (first image 28.4 s to 12.9 s), warm 4.1-4.3 s to 4.2-4.6 s (first image about 1.0 s in both), cache 3.0 GB to 746 MB. Sky + Ground composition warm 15.8 s to 15.0 s. 39 related test files pass; `test_gpu_scene` now expects the 2x level. Ruff and scoped mypy clean. The `test_phase8d_stellar_gain` collection needs `python -m pytest` (imports `tools`). Not checked: the packaged desktop.
- **Recorded:** [Q-069](questions_open_topics.md#q-069---cold-sky--ground-composition-preview-takes-about-9-minutes): the cold Sky + Ground composition preview takes 515-579 s.
- **Next:** Profile Q-069; a beta build when the owner wants to try this from the EXE.

### 2026-12-12 - Cold Sky + Ground preview: 579 s to 53 s (Q-069)

- **Changed:** Profile of the cold `s4_sg` composition preview (715 s under cProfile): 651 s built the 15 decode cache entries (5 panels x gap-filled sky, plain sky twin, ground) in about 2,560 strips. `_strip_rows` divided the budget by the cost of one row, which for `GapFilledSource` already holds the whole halo (edge refiner halo + gap band + smoothing halo), so strips were a few rows tall and each read hundreds of halo rows again. A Neon read-only review found the same causes. Fixes: (1) strips get at least twice the halo rows (halo at most a third of a read), from the fixed and per-row parts of `tile_bytes`, within the budget, 256 rows minimum; (2) the edge refiner fills unusable guide pixels with a per-panel median from its strip sample instead of each tile's median (labels no longer depend on the tiling; mark `edge-refine-v3`) and skips tiles without both labels; (3) tonal star cutouts read the new `coarse` view (saved mask cells, no refinement or gap fill, no halo), tonal store `tonal-v2`; (4) uncompressed TIFF reads of at least half a row read the row span at once; (5) missing cache entries are built three panels at a time (`DecodeCache.ensure`, `_build_entries`), each with a budget share, failures left to the sequential open.
- **Checked (source):** `pano16-denoise`, fresh caches. Composition cold 579 s to 53.3 s (first image 48.3 s), warm 14.2 s (was 15.0 s). After fixes 1-3 only: 120.7 s. Sky-only cold 16.3 s to 9.0 s, warm 3.9 s. New tests: cached levels of a refined, gap-filled source are equal for two strip sizes; the coarse view reads the saved sky cells without a halo. A test with unusable pixels at the boundary showed that the per-tile median did not change labels there, so the tiling dependence was theoretical. Related numerical and integration files: 235 passed, 2 skipped (before the parallel builds); TIFF files 40 passed. Ruff and scoped mypy clean. Peak private memory of the cold composition preview 4.3 GiB (1.3 GiB after loading) against the 8 GiB working budget. Neon review of the diff: three findings confirmed and fixed (a panel whose two-row strip exceeds its parallel budget share is left to the sequential build with the whole budget; `_build` keeps an entry another thread completed and duplicate keys are queued once; complete entries do not count when the budget is shared), plus agy tests for them and for the `coarse` views (two weak assertions strengthened, then approved). Related files after the review fixes: 242 passed, 2 skipped before them, the 39 touched-file tests after them. Not checked: the packaged desktop.
- **Next:** About 40 s of the remaining cold time is still the 15 entry builds: each panel's file is decoded and edge-refined three times (sky, twin, ground), and the twin's pixels are read only for coverage. Measure peak memory, then decide whether one pass per strip should write all three entries.

### 2026-12-12 - Single-pass decode cache build of Sky + Ground views (Q-069)

- **Changed:** The owner asked for the single pass and a comparison. A Sky + Ground panel's gap-filled sky, plain sky twin and ground entries are now written in one strip loop (`DecodeCache.ensure_group`, `_write_group`). The views share a `SharedReads` (raw read, mask labels, edge refinement) whose last read window serves the other views inside a build; a view uses only labels at least the refiner halo inside its read, and the filled sky reads fresh. `_layer_sets` asks the sky set for the ground views (`ground_views=True`), so the ground set finds its entries complete (checked on `s4_sg`: 5 group builds, no ground-set builds). Group strips follow the widest halo and shrink only for the budget. Masked sources use `np.where` instead of boolean indexing (strip masking 0.46 s to 0.10 s); five panels build at once instead of three.
- **Checked (source):** A/B against `16652da`, `pano16-denoise`, fresh caches, two alternating runs each: composition cold 56.6/57.7 s to 37.3/37.9 s (first image 51.7/52.6 s to 32.5/32.9 s), warm 14.9/14.7 s to 14.8/15.6 s; sky-only cold 9.3/9.4 s to 8.1/8.5 s, warm 3.8/3.9 s to 4.1/4.3 s (within noise or a small cost, not examined). The 15 cache entries of both versions have the same keys and identical arrays. Peak private memory 5.9 GiB of the 8 GiB budget (2.95 GiB with three workers and the old strip sizes). Sequential build time 127.5 s to 98.9 s before the strip fix. Neon review: group strips took the narrowest view's height (fixed), unrefined selections bypassed the shared reads (fixed), photo-wrapped path untested (agy tests added: shared window, group equals separate builds, one file read per strip including photo-wrapped views, ground entries from the sky pass for linear and photo projects, group strip height; a weak strip test rewritten by the lead and checked by mutation). Related files: 270 passed, 2 skipped. Ruff and scoped mypy clean. Not checked: the packaged desktop.
- **Next:** The remaining cold time is the gap-filled sky view (fill, refinement), 2 x 2 averaging of three views and the preview render; warm time is unchanged at about 15 s. Owner: beta build or further profiling.

### 2026-12-12 - Release candidate 0.2.0

- **Changed:** The owner asked for 0.2.0 as a release without a beta (0.1.0 is published). `pyproject.toml` 0.2.0 (a first 0.2.0b1 commit was superseded before any build was kept); `origin/main` (README download steps, PR 9) merged; README link names 0.2.0. [`packaging/check-windows-desktop.py`](packaging/check-windows-desktop.py) now checks the overlap highlight as the canvas overlay toggle the UI redesign moved it to (the hidden checkbox failed the check). Annotated tag `v0.2.0` on `a35f92607c89bfbbaddb40d72b9d4805255f76ec`, local only. Bundles `dist/AstroMosaic-0.2.0-windows-x64/` and `dist/astromosaic-cli-0.2.0-windows-x64/` with `BUILD-INFO.json` (build start 2026-12-12T22:03:18+03:00; desktop launcher SHA-256 `538ED3A0885DED9912E2CCFC99A43ACF171CC819773D0B4BB9702F086D20BE33`, CLI `D5B408DD0ED2E39ACB22CF62D522E2C3E8CFE92103F00BD8FA0259DDA46CB597`); ZIPs, source archive from the tag, `dist/release-0.2.0/SHA256SUMS.txt` and `notes.md`.
- **Checked (source):** `poetry check --lock`; Ruff on `src tests packaging`; full suite 973 passed, 15 skipped (without `test_real_composition.py`); desktop check `--in-process` on CPU.
- **Checked (package):** Built from a clean worktree of `a35f926` (`.tooling/desktop-0.2.0b1/release`) with `poetry.lock`, CPython 3.13.18. CLI `--version` 0.2.0; packaged CLI check passed; packaged desktop check passed on CPU and OpenGL (RTX 4070, GPU scene active); no FFmpeg plugin or Tcl/Tk; desktop 358 MB. Title `s4_sg.astromosaic — AstroMosaic 0.2.0`; through the command panel (Windows UI Automation, second monitor) `session open` and `session preview` of `data/pano16_denoise/s4_sg.astromosaic` on an empty cache wrote 15 entries plus `tonal` within 26.7 s. Launcher and archive checksums re-verified. Not checked: clean machine (Q-065), the long real-data composition test.
- **Next:** Owner: push `main` and tag `v0.2.0`, publish the GitHub release with the three archives, `SHA256SUMS.txt` and `notes.md`. Done the same day on the owner's approval: `main` and `v0.2.0` pushed, [release](https://github.com/Batu-98/AstroMosaic/releases/tag/v0.2.0) published as latest; the downloaded assets match `SHA256SUMS.txt`.

### 2026-12-12 - R8 design: wide-field star catalog and pattern anchors

- **Changed:** The owner asked to use Gaia DR4 (released 2026-12-02) for an own wide-field catalog installed with the application. Design [R8](docs/superpowers/specs/2026-12-12-r8-wide-field-catalog-design.md), [ADR-0043](docs/adr/0043-wide-field-pattern-anchors.md), stage R8 in the [plan](docs/core_base_update.md#r8--wide-field-star-catalog-and-pattern-anchors), [Q-070](questions_open_topics.md#q-070---gaia-dr4-and-bright-star-data-license-for-a-bundled-catalog) for the data license; pointers in Q-063 and Q-005. A third anchor source `wide-pattern` matches sky-mask star rays to a small DR4 catalog (G 9–10 plus a bright-star supplement) by four-star angle patterns with a log-odds gate; the rest of Align is unchanged.
- **Checked:** Gaia data license read on the ESA pages (CC BY-NC 3.0 IGO, credit "ESA, Gaia DPAC"); SetiAstro Suite Pro's DR4 work read locally (XP library G 4–17 and astrometric tiers; GPL-3 code); tetra3 is Apache-2.0. Documentation only; no code changed.
- **Next:** Owner decides Q-070 delivery. Lead: measure detection depth on the regression set to fix the catalog limit, then the builder and reader.
- **Decision (2026-12-12, owner):** The R8 catalog ships as a separately licensed data component installed with the application (Q-070 option a). The bright-star supplement comes from the Hipparcos new reduction table in the ESA Gaia archive, so one archive license covers the component. Design, ADR-0043 and the plan updated.

### 2026-12-13 - R8 implemented: bundled star catalog and wide-pattern anchors

- **Changed:** Branch `r8-wide-field`. `tools/build_star_catalog.py` builds the catalog component from the ESA archive: Gaia DR4 `gaia_source` G < 10 (474,739 stars, fetched in 192 HEALPix source_id ranges because anonymous jobs stop at 60 s; a range that times out is split) plus 51 Hipparcos new-reduction stars (Hp < 6.5) that Gaia lacks, moved from 1991.25 to 2017.5. `astrometry.star_catalog` memory-maps it (`stars.npy` 20 B per star, 1-degree cells, cone queries, SHA-256 checks, `find_catalog`: configured path, `ASTROMOSAIC_STAR_CATALOG`, beside the EXE, `%LOCALAPPDATA%\AstroMosaic\catalog`). `astrometry.star_patterns` builds astrometry.net-style quads (six A-B arc bands 3.2-53.7 degrees, local-maximum pattern stars, 4D codes; 86,442 quads). `alignment.pattern_anchor` matches a panel's rays through the frame camera to the quads (KD-tree on codes, A-B arc within 5 % of the frame focal length, Kabsch rotation) and accepts a pose at log-odds >= ln(1e9) against Poisson chance matches, not counting the four quad stars. `collect_anchors` tries `wide-pattern` after sidecars and before ASTAP (blind for the first panel, then a check against the predicted pose; 60 s budget bounded by the anchor budget; panels of at least 8 degrees). Catalog matching uses the bundled catalog when no ASTAP catalog is set. The guided workflow marks wide sky panels "Anchored at Align" when the catalog is found and the project has at least two sky panels, so `astromosaic mosaic` and the desktop skip per-panel ASTAP solves for them. CLI `align --star-catalog`, `--no-pattern-anchors`. `wide-pattern` candidates have their own 8 px fit limit (their correctness comes from the log-odds; the fit measures the lens model, which catalog matching refines). Manifest version 20 records `wide-pattern` anchors. Component: 12.5 MB, two builds from the same inputs byte-identical.
- **Checked (real data, source):** Blind per panel: `pano16-denoise` 5/5 (0.2-0.4 s each), Test1 2/2, `panaroma1` 21/23 (median 0.2 s, max 4.8 s); Dead Tree 20 mm 4/4 and Milky Way Tree 35 mm 3/3 in Align (public set 7/7; ASTAP 0/7). Full Align without ASTAP: `pano16-denoise` 5/5 anchored, anchor phase 0.4 s (ASTAP phase was 320 s), 6,869 catalog matches P95 1.57 px; `panaroma1` 23/23 anchored, 35,409 matches P95 1.35 px. Bundled vs ASTAP D20 catalog matching (D50 not installed): Test1 P95 2.82 vs 2.68 px (+5 %), `pano16-denoise` 1.569 vs 1.558 px (+0.7 %), lens fits equal. 1,000 random star fields against the real catalog: 0 accepted, best log-odds 7.2 (threshold 20.7), median 1.9 s, max 10 s. Synthetic blind solves recover the pose to about 10 arcsec. Guided flow `astromosaic mosaic` on `pano16-denoise` with `ASTROMOSAIC_STAR_CATALOG` and no ASTAP: no plate-solve stop, 5/5 anchored, export done in 44 s in total (R7: 407 s, of which 320 s ASTAP).
- **Checked (tests):** Full suite on the final code: 1006 passed, 18 skipped, 1 failed (`test_mosaic_flow_reaches_align_with_bundled_catalog` used a one-panel project, which the two-sky-panel rule now sends to the per-panel solve; changed to two panels, the flow and workflow files pass, 41 tests). Ruff and scoped mypy clean on the changed files. Two Neon reviews: round 1 blocked on a module-level KD-tree cache keyed by `id()`, a chance density over the wrong area and counting the quad stars as evidence (all fixed), plus cancellation, manifest validation, catalog matching with pattern anchors off and the pattern budget; round 2 found the 10 % arc tolerance unreachable with rotation-only verification (now 5 %), missing tests (added) and two low items (fixed).
- **Not checked:** packaged build (the component is not yet copied into the Windows bundle), capture-time proper motion and planet exclusion, Plate Solve settings display of the catalog. [Q-071](questions_open_topics.md#q-071---r8-follow-up-items).
- **Next:** Package the component into the Windows build and release notes (Q-070, Q-071), then a beta for the owner.

### 2026-12-13 - Beta 0.3.0b1: R8 star catalog packaged

- **Changed:** `packaging/build-windows.ps1 -StarCatalog <folder>` (default `.tooling/r8-catalog/catalog`) opens and checks the catalog component, then copies it to `catalog/` beside both launchers; `write-windows-notices.py` adds a "Star catalog data" section (CC BY-NC 3.0 IGO, credit ESA, Gaia DPAC, not covered by the GPL) to `THIRD_PARTY_NOTICES.md`; `docs/windows-release.md` documents both. Version 0.3.0b1. Seti Astro Suite Pro for comparison downloads its Gaia files from its own storage and gives only the ESA/Gaia/DPAC credit; our component carries its license text, credit and manifest.
- **Checked (package):** Built from a clean worktree of `fb8fdb9ca8f287dce49abd855aae78a5e0b1342b` (`.tooling/desktop-0.3.0b1/release`) with `poetry.lock`, CPython 3.13.18, build start 2026-12-13T12:19:58+03:00. `dist/AstroMosaic-0.3.0b1-windows-x64/AstroMosaic.exe` SHA-256 `E1C3C23FFBD9F0F9B48C03D182BC6653C3381E46DD1E80F717AF928C6239F655` (370 MB folder); `dist/astromosaic-cli-0.3.0b1-windows-x64/astromosaic-cli.exe` SHA-256 `81D29D9DFA6F2BA8EEDADBF7C59DB15440C968BE7381268787F905037563F23E` (285 MB); both match `BUILD-INFO.json`. CLI `--version` 0.3.0b1; title `Untitled — AstroMosaic 0.3.0b1 (Beta)`. Packaged CLI check passed; packaged desktop check passed on CPU and OpenGL. Packaged `astromosaic-cli mosaic` on `pano16-denoise` with no ASTAP and no catalog variable found `catalog/` beside the executable: 5/5 anchored, export written, 64 s in total.
- **Not checked:** clean machine; desktop guided Align by hand on the packaged build.
- **Next:** Owner trial of the beta; merge `r8-wide-field` into `main` on the owner's go-ahead; Q-071 items 2-6.

### 2026-12-13 - Release 0.3.0 prepared (R8 star catalog)

- **Changed:** README presents the built-in catalog (intro, "What it does", Install step 3, plate solving, reference data, license note; Q-071 item 7) and the guide's Align step; version 0.3.0. Annotated tag `v0.3.0` on `f67e985b3de453aceeca7476f57d66378451fe8d`, local only. Bundles `dist/AstroMosaic-0.3.0-windows-x64/` and `dist/astromosaic-cli-0.3.0-windows-x64/` with `BUILD-INFO.json` (build start 2026-12-13T20:23:01+03:00; desktop launcher SHA-256 `D877996B2534F1BEFE92F7513610F0110E2D6B67C3DC7513C55AAE9BABB4AB3B`, CLI `6C40670B83937D7312441B42EF8997E8D00E70B8FF162ACCA43B7BA63EB1412E`); ZIPs, source archive from the tag, `dist/release-0.3.0/SHA256SUMS.txt` and `notes.md`.
- **Checked:** Full suite 1006 passed, 18 skipped, 1 timeout (`test_command_panel_runs_saved_projects_and_cleans_cancelled_exports`, a 20 s subprocess limit during a 28-minute run under load; its file passed alone, 3 tests). Built from a clean worktree of the tag (`.tooling/desktop-0.3.0/release`) with `poetry.lock`, CPython 3.13.18: CLI `--version` 0.3.0, title `Untitled — AstroMosaic 0.3.0`, packaged CLI check and desktop check (CPU, OpenGL) passed, catalog in both bundles, no FFmpeg plugin or Tcl/Tk. Packaged guided flow on `pano16-denoise` without ASTAP: 5/5 anchored, export in 46 s.
- **Not checked:** clean machine (Q-065), the long real-data composition test.
- **Next:** On the owner's go-ahead push tag `v0.3.0` and publish the GitHub release with the three archives and `SHA256SUMS.txt`; then close Q-071 items 1 and 7.

## 2026-12-13 - Dark photo previews open in Use Preview Tone

- Owner preferred this to the linear sRGB default of the previous entry, which would brighten camera sRGB images; that change is reverted (`27cb921`) and the profile default stays Auto.
- `photo_needs_stretch` (display.py) flags a photo whose sRGB-encoded median luminance is below 0.05 (about 13 of 255). The viewport picks Use Preview Tone for such a frame and Preserve Tone otherwise, when a photo preview first appears; a tone the user picks holds until another project opens.
- Checks: tests4 with Auto is flagged and opens stretched; with linear sRGB it is not flagged. Viewport, preview-settings, desktop project and preview tests: 73 passed; ruff and mypy clean on changed files.
- Next: the owner may still assign linear sRGB on PixInsight exports for correct tone; then the 0.3.0 publish decision.

## 2026-12-13 - Release 0.3.0 rebuilt with the preview tone change

- The unpublished local tag `v0.3.0` moved from `f67e985` to `e136293ccd9e91120f65104b3d6af6b9aef3058e` (adds dark photo previews in Use Preview Tone); the earlier 0.3.0 packages and archives were never published and were replaced.
- **Checked (package):** Built from a clean worktree of the tag (`.tooling/desktop-0.3.0/release`) with `poetry.lock`, CPython 3.13.18, build start 2026-12-13T23:15:10+03:00. `dist/AstroMosaic-0.3.0-windows-x64/AstroMosaic.exe` SHA-256 `16D39BBDF321419274B50816F857B92C16CFF3F65B6CD9D221AC0F0DAB132E4F`; `dist/astromosaic-cli-0.3.0-windows-x64/astromosaic-cli.exe` SHA-256 `B104FC5C783BD00779CACFBC8D9237A86340A997B8D4C790240A550CC995914C`; both in `BUILD-INFO.json`. CLI `--version` 0.3.0; packaged CLI check and desktop check (CPU, OpenGL on RTX 4070) passed; 10 catalog files in each bundle. Packaged guided flow on `pano16-denoise` without ASTAP: 5/5 anchored, export in 87 s.
- Archives in `dist/release-0.3.0/` with `SHA256SUMS.txt` and `notes.md`: source `99751723...`, desktop `38de3c54...` (152 MB), CLI `c7d3b156...` (121 MB).
- Not checked: the tone change exercised in the packaged desktop by hand, a clean machine (Q-065), the long real-data composition test.
- Next: the owner's go-ahead to push main and `v0.3.0` and publish the GitHub release; then close Q-071 items 1 and 7.

## 2026-12-14 - Horizon panoramas open in Mercator after Align

- Owner report: after Align a `pano16-denoise` preview drew a C-shaped arc. Cause: the default TAN grid is framed north up, so a row panned at one altitude (a small circle around the zenith) projects as an arc; the cylindrical grids already level to the pan axis.
- `with_panorama_grid` (storage/project.py) switches an auto-framed TAN grid to MER on the first Align (no current alignment before, no projection lock) when `pans_horizon` (ground_offset.py) finds a pan about the images' vertical. A tilt about the image rows (a vertical panorama) keeps TAN. Desktop Align, `align --save` and the guided flow use it; `pan_axis` was extracted from `level_frame`.
- Checks (source, built-in catalog): `pano16-denoise` and Milky Way Tree open in MER as a level horizon band; Dead Tree (vertical) keeps TAN; a second Align keeps the grid. Ground offset, GPU layer scene, CLI flow, project, Sky + Ground and desktop project tests: 125 passed; ruff and mypy clean on changed files.
- Owner question on the GPU texture budget: half the reported dedicated VRAM, at most 4 GiB (1 GiB when unknown), per the nightscape plan; finer pages are evicted LRU and views fall back to coarser levels. No change.
- Next: the release decision for 0.3.0 now that main has changes after the local `v0.3.0` tag.

## 2026-12-14 - GPU texture budget is 90 % of video memory and a setting

- Owner request: raise the GPU preview texture budget to 90 % and make it a setting. `GpuMosaicCompositor` now takes `vram_share` (default 0.9, clamped to 10-95 %) of the reported dedicated memory, with no 4 GiB cap; 1 GiB stays the fallback when the driver reports none. Settings -> GPU Acceleration has a "Video memory for preview textures" percentage saved as `preview/vramPercent`; a lower value releases pages at once.
- Checks: RTX 4070 reports 11.99 GiB, budget 10.79 GiB. GPU mosaic, layer scene, analytic shader, GPU settings, sky viewport and Sky + Ground tests on the native GPU: 112 passed; ruff and mypy clean on the changed files. Not checked in the packaged app.
- Risk: at 90 % a large project can hold most of the card's memory while open; the driver then pages other applications' memory. Lower the setting if other GPU programs slow down.
- Next: the 0.3.0 release decision (main is ahead of the local `v0.3.0` tag).

## 2026-12-14 - Release 0.3.0 published

- The local `v0.3.0` tag was moved to `6944bde` (dark photo tone, Mercator grid for horizon panoramas, GPU memory setting) before any push; the earlier local builds were never published. Pushed `main` and the annotated tag; published [AstroMosaic 0.3.0](https://github.com/Batu-98/AstroMosaic/releases/tag/v0.3.0) as Latest with the desktop, CLI and source ZIPs and `SHA256SUMS.txt`.
- Build: clean worktree of `v0.3.0`, `poetry.lock`, CPython 3.13.18, catalog `dr4-g10-1`. Launchers: `AstroMosaic.exe` C6042902CDF6B08BEF8637374CD02006EF3F22C776CDCB468B7C8CEF30209FC8, `astromosaic-cli.exe` 87BE240F97DB8C55C4B6D9874C2988A049CD35D1EB09B1FAD099DB3318B9486E.
- Checks: `poetry check --lock`; CLI `--version` 0.3.0; window title `AstroMosaic 0.3.0`; packaged CLI check and desktop check on CPU and OpenGL (RTX 4070, budget 10.8 GiB) passed; packaged `mosaic` on `pano16-denoise` anchored 5/5 and exported in 37 s (warm cache); downloaded release assets match `SHA256SUMS.txt`. Not checked: clean machine (Q-065), full suite after `f67e985`.
- Q-071 items 1 and 7 closed.
- Next: Q-071 items 2-4 and 6.

## 2026-12-15 - R9 planned: RC Astro panel enhancement

- The owner asked for BlurXTerminator and NoiseXTerminator support. RC Astro now ships a stand-alone CLI for host applications (JSON parameter documents, NDJSON progress, exit code 77 when unlicensed, `--host`). Open alternatives were checked: GraXpert models are CC BY-NC-SA 4.0, and the Cosmic Clarity models are proprietary.
- Checked on the owner workstation: CLI 2.7.0 with BXT ML5 and NXT ML3 licensed. A 1024 px float32 crop of `pano16-denoise` ran in 3.5 s (NXT) and 2.8 s (BXT correct-only) on the RTX 4070, with output float32 and the same geometry. The CLI rescales float values outside [0, 1] and clamps negatives, so AstroMosaic will map values itself.
- Wrote the [R9 design](docs/superpowers/specs/2026-12-15-r9-rc-astro-enhancement-design.md), [ADR-0044](docs/adr/0044-external-rc-astro-enhancement.md) (proposed), stage R9 in the [reorientation plan](docs/core_base_update.md#r9--rc-astro-panel-enhancement) and [Q-072](questions_open_topics.md#q-072---r9-rc-astro-enhancement-open-items). Enhanced frames are excluded from mask training samples.
- Checks: content and link review only (documentation change).
- Next: R9.1 adapter and fake CLI after the owner approves the design.

## 2026-12-15 - R9.1 RC Astro CLI adapter

- Branch `r9-rc-astro`. New Qt-free `astromosaic.external.rc_astro`:
  - finds the CLI (setting, `PATH`, `%ProgramFiles%\RC-Astro\CLI`)
  - reads the products, license and device document (schema 3 or later, warns above 6, never keeps the account key)
  - queries a product's model version
  - runs bxt or nxt with NDJSON progress, stage callbacks, warnings, exit code 77 as an unlicensed error, cancellation and timeout
  - deletes partial outputs on failure and refuses to overwrite its input
- `tests/fixtures/fake_rc_astro.py` emulates the CLI for CI.
- Coded by agy. The review approved with three low findings, which the lead confirmed and fixed: the cancel poll while waiting for exit, the input/output same-path guard, and closing pipes only after their reader thread ends.
- Checks:
  - `tests/numerical/test_rc_astro.py` and `tests/integration/test_rc_astro_real.py` pass (18), including a real NXT run on the owner workstation.
  - Ruff, format and mypy on the new package pass.
  - Full suite not run (phase end).
- Next: R9.2 value map, sky blend and enhancement cache (lead).

## 2026-12-15 - R9.2 enhancement core: value map, sky blend, cache

- New Qt-free `astromosaic.pipeline.enhancement` works on the raw full-frame source, so photo profile, EV and tonal changes never rerun RC Astro. For each panel it:
  - reads the panel in strips;
  - maps the samples into [0, 1] with an invertible affine map, filling invalid pixels with the median of the valid ones;
  - runs BXT, blends it through a smoothed ground mask (σ 8 px), then runs NXT;
  - inverts the map and keeps the source validity;
  - stores `pixels.npy` and `valid.npy` in a per-user LRU cache (`…/cache/enhancement`, 20 GiB) built in `.part` folders.
- `EnhancedPanelSource` adds `rc-astro:<key>` to `mask_provenance`, so the decode-cache keys stay apart, also behind a sky selection.
- Found on the real CLI: NXT refuses `--denoise` with `--denoise-color`. A separate color strength now uses `--denoise-intensity`.
- Measured on `pano16` DSC07211 (Q-072 items 1 and 5):
  - 61–70 s per panel (BXT 36–40 s, NXT 16–20 s), with a peak working set of 0.94 GiB and a 0.44 GiB entry;
  - the scale check agrees within 0.03 % (median);
  - sky noise is 74 % lower on a 1024 px crop.
- Tests are by agy (16, approved). The lead added the reviewer's two assertions and, after a lead-code review, fixed two findings: a cache entry without `valid.npy` counts as incomplete, and settings are checked before a cache hit. The adapter, enhancement and real-CLI tests pass (36); Ruff and mypy are clean.
- Next: R9.3, the manifest version 21 settings, the use of enhanced sources by Align, preview and export, and the stale-alignment rule.

## 2026-12-15 - R9.3 project settings, staleness and pipeline wiring

- Manifest version 21 adds an `enhancement` block: on/off, BXT and NXT settings, excluded panels and the CLI and model versions of the last build. Projects without it keep their old version and load with enhancement off. Each panel has an `enhance` flag.
- Entry keys and the alignment token come from the manifest alone, never from a CLI probe. `alignment_sources_key` adds a line only for enhanced panels, so existing alignments stay valid. New settings or a rebuild with new tool versions make the alignment stale; mask edits rebuild the entry only.
- New `astromosaic.pipeline.project_enhancement`: the per-panel plan (BXT dropped for non-linear and ground-only panels), entry lookup, the *Missing* list and `enhance_project`, which builds missing entries and records the tool versions.
- `open_panel(..., enhancement=...)` wraps the raw reader before any sky or ground selection. Sky and ground renders, gap fill, previews and Align star detection and anchoring read the entries. Plate solving, inspection, masks, ground features, thumbnails and control points stay on the plain files.
- Exports refuse panels without an entry (`EnhancementMissing`); previews and Align show them plain with a warning.
- Lead wrote the core; agy wired the render and Align paths and wrote 8 tests (review approved, no findings).
- Measured on `pano16` with the real CLI (Q-072 item 4): enhanced Align placed 5 of 5, with 7 accepted links against 6 and 681 inliers against 604. The largest link P95 fell from 4.99 to 4.67 px, but two links rose by 0.19 and 0.33 px. Building five entries took 215 s; a second run reused them in 0.3 s.
- Checks: 190 targeted tests pass (mosaic, preview, gap fill, composition, project, manifests, layered sets, Align, enhancement); Ruff and mypy are clean on the changed modules. Full suite not run (phase end).
- Next: R9.4 CLI commands (`tools rc-astro`, `project set-enhancement`, `project enhance`, build-first in `mosaic` and `project export`) and export reporting (agy).

## 2026-12-17 - R9.4 RC Astro CLI commands and export reporting

- New commands: `astromosaic tools rc-astro` (detection, versions, licenses, devices; `--json`), `project set-enhancement` (BXT/NXT settings, `--off`, panel include/exclude, writes a project copy) and `project enhance` (builds the entries, records the tool versions in the copy, progress and `--json`).
- Build-first: `project export`, `project export-photo` and the project flow of `mosaic` call `ensure_enhancements` (lead, `pipeline/project_enhancement.py`). Without a CLI the project is unchanged and the export refuses naming the panels; changed CLI or model versions are refused with a pointer to `project enhance` and Align. `--rc-astro` and `--device` select the CLI and device.
- Reporting: exports carry an `enhancement` block (products, settings, tool versions, enhanced panels) in the CLI JSON, and `HISTORY` lines per enhanced input (products, CLI and model versions, settings) in FITS and XISF headers through `_Panel.enhancement`.
- Lead wrote the helpers and the HISTORY plumbing; agy wired the CLI and wrote 4 tests. Neon review (2 passes, commits df49db2 and be2b21c): first pass blocked on `export-photo` applying profile options after the build, a product toggle refused as a version change, render progress printed by `project enhance`, and an em-dash in `tools rc-astro`; all fixed. Second pass: a mypy error in a test and build progress in `export`; fixed. Follow-up tests (agy, 2026-12-18): export-photo profile override builds for the final profile, a changed model version with the same CLI is refused, and `mosaic` flow builds the enhancement first.
- Checks: 47 enhancement and CLI tests pass; photo, derived WCS, refinement and panel-link tests pass except `test_star_lists_round_trip_and_turn_into_a_control_frame`, which fails on a missing `tools` module before this change. Ruff check and mypy clean on the changed modules. Full suite not run (phase end).
- Next: R9.5 preferences page, Enhance Panels dialog and panel badges (agy), then R9.6 real-data acceptance.

## 2026-12-17 - R9.5 RC Astro desktop: settings page, Enhance Panels, badges

- Settings > RC Astro… (`ui/rc_astro_settings.py`): executable and device are per-user QSettings. The dialog probes the CLI off the UI thread and shows the version, the license state of each product and a device picker, with Browse…, Re-check and Open RC Astro account.
- Tools > Enhance Panels… (`ui/enhance_panels.py`): BXT and NXT controls, a per-panel include list with the reason BXT does not run on a panel, a cache size estimate, and Run, Apply and Cancel. Run builds the entries in `EnhanceJob` with progress and cancel; the settings change and the build are separate undo steps, and the build records the tool versions (a saved alignment becomes stale as designed). Cancel leaves no partial entry (core guarantee).
- Panel table: an *Enhancement* column with *Enhanced* or *Missing*, computed by `EnhancementStatusJob` off the UI thread. New core helper `panel_enhancement_states` serves the badges and the dialog.
- Decisions that differ from the spec text: the menu item is disabled without a CLI only when the project's enhancement is off, so a project opened on another machine can still turn it off; there is no per-panel *Stale* badge (staleness is project-wide through the alignment), recorded in Q-072.
- Lead wrote the core helper and fixed review findings. agy wrote the UI; the reviewer's first pass blocked on a crash when the dialog closed during its check, Run with enhancement unchecked, wrong dialog badges, a status-job race and stale previews; all were confirmed and fixed, and a second pass found an endless status-check loop on unreadable panels, also fixed.
- Checks: 34 UI tests pass (settings dialog, Enhance Panels, redesign, guided workflow); Ruff and mypy are clean on the changed modules. The dialog rendered offscreen without fonts, so the layout was inspected but not the text; not yet seen on the second monitor. Full suite not run (phase end).
- Next: R9.6 real-data acceptance on `pano16` with the real CLI, then the packaged beta.

## 2026-12-18 - R9.6 real-data acceptance on pano16 (source)

- Run from source with RC Astro CLI 2.7.0 (BXT ML5, NXT ML3, RTX 4070) on the prepared linear `pano16` TIFFs (`output/r0-baseline-pano16/linear`). One Sky + Ground base project (`create --mode sky-ground`, `auto-masks`) branched into a plain and an enhanced project (BXT correct-only, sky only; NXT 0.75), so the masks are the same. Both Align with the built-in catalog. Fresh enhancement cache. Work folder `output/r9-acceptance/` (not versioned); measurement rules in `tools/r9_enhancement_measure.py`, fixed before any result was seen.
- Check 1:
  - Time: five entries in 200 s, BXT 16.7-19.8 s and NXT 12.7-13.3 s per panel (reported, not gating).
  - Align: both place 5 of 5 (one anchored frame). Accepted star links 6 against 5 (new 2-3 link), matches 731 against 682, overall adjusted P95 0.457 against 0.607 px. The P95 reading was chosen after the run, and two metrics exist:
    - adjusted edge P95 (`adjustment.edges`): 1-2 1.061 to 1.130, 3-4 0.832 to 0.915, 1-3 0.520 to 0.438, 2-4 0.540 to 0.449, 3-5 0.615 to 0.420 px; largest rise 0.083 px (3-4), passes per link;
    - pre-adjustment link residual P95 (`links`, the R9.3 metric): 1-2 3.951 to 3.767, 3-4 4.256 to 4.303, 1-3 4.418 to 4.525, 2-4 4.585 to 4.416, 3-5 4.125 to 4.032 px; 1-3 rises 0.107 px, so the per-link reading fails by 0.007 px, while the largest link improves (4.585 to 4.525 px).
    The owner decides the reading (Q-072 item 4).
  - Sky noise: linear sky exports on one shared MER grid (21,507 × 6,617 px at 40.75″/px, fitted once from the plain project). Over 1,312 fully valid 128 px boxes, the robust sigma ratio is 0.292 median (P10-P90 0.25-0.40), a 70.8 % reduction (target at least 30 %).
  - Corner FWHM: AstroMosaic's own detector on each panel's sky selection, plain source against cache entry, stars matched within 1.5 px. All 13 corners with at least 10 matched stars are smaller with enhancement, for example 2.85 to 2.17 px and 3.55 to 2.13 px.
  - Ground halos: composition exports `plain_comp.tif` and `enh_comp.tif` are written for the owner's check. Not yet checked.
- Check 2: a second `project enhance` reused all five entries in 2 s (it still probes the CLI for versions). The no-CLI evidence is check 4: with the CLI hidden and the entries present, the export succeeds.
- Check 3: NXT 0.75 to 0.6 rebuilt all five entries (185 s) and made the alignment stale. A sky mask edit on panel 3 rebuilt only panel 3 (36 s, the others reused) but left the alignment current. This follows the R9.3 rule (mask edits rebuild the entry only) and differs from the design text; recorded in Q-072.
- Check 4: with the CLI off PATH and out of Program Files (in-process, because Windows refills `ProgramFiles` in child processes), `tools rc-astro` reports not found, the export refuses and names all five panels, nothing is written, and the preview path keeps the panels plain with the warning.
- Check 6: cancelling 25 s into a full-panel build through `JobContext` (the desktop Cancel path) raised `MosaicCancelled` within 2.5 s, left nothing in the cache folder and no `rc-astro.exe` running.
- Not checked yet: check 5 (desktop and CLI give the same export) and check 7 (packaged beta).
- Phase-end source checks: full suite (`python -m pytest`, without `test_real_composition.py`) 1072 passed, 18 skipped, 2 failed in 15 min. Both failures were `test_panel_grid_edits_and_appearance`, whose column order predated the R9.5 *Enhancement* column; the expectation now includes it and the file passes (5). An R9.5 test added a mypy error (`QAction.menu()` typed as `QObject`), now narrowed. Ruff is clean; mypy has 21 errors, as on `main`.

## 2026-12-18 - Beta 0.4.0b1 (R9 RC Astro enhancement), packaged acceptance

- Version 0.4.0b1 (`b53935f`, minor step: new feature and manifest version 21). Built from a clean worktree of `b53935fb6d47d5af853c69afe5e7cae29c4b8a33` (`.tooling/desktop-0.4.0b1`) with `poetry.lock`, CPython 3.13.18, build start 2026-12-18T09:48:44+03:00. `dist/AstroMosaic-0.4.0b1-windows-x64/AstroMosaic.exe` SHA-256 `61A069BC4B1F00C0448CA1B2207BA835AFD8C8E1D8D43449270994D844DCC6C0`; `dist/astromosaic-cli-0.4.0b1-windows-x64/astromosaic-cli.exe` SHA-256 `F4321FDEF5E56C59CEE15129D3DBB7C6EBE400F1A76DEBEBEF5256716D21ABE2`; both match `BUILD-INFO.json` and its commit.
- Packaged checks: CLI `--version` 0.4.0b1; title `Untitled — AstroMosaic 0.4.0b1 (Beta)`; packaged CLI check passed; packaged desktop check passed on CPU and OpenGL (RTX 4070, GPU scene active).
- Acceptance check 7: the packaged CLI found RC Astro CLI 2.7.0 in Program Files, built the five `pano16` entries in a fresh cache (BXT 16.3-16.9 s, NXT 12.9-13.1 s per panel), aligned with the bundled catalog (5 of 5, 6 links, P95 0.457 px, every link equal to the source run) and exported the sky on the shared grid with the same 70.8 % noise reduction as from source.
- Not checked: the owner's ground halo check, desktop against CLI export (check 5), the Enhance Panels dialog on the second monitor, and a clean machine. `THIRD_PARTY_NOTICES.md` does not yet name RC Astro as an optional, separately licensed external tool (design section 10); due before the 0.4.0 release.
- Next: owner review of the beta and the halo check; then merge `r9-rc-astro` into `main`.
- Follow-up (same day, after an advisor review of the records): the R9.6 entry now gives both link P95 metrics; on the R9.3 pre-adjustment metric link 1-3 rises 0.107 px, so the per-link reading fails by 0.007 px and the reading goes to the owner (Q-072 item 4). The `mosaic` flow ran on real data for the first time with enhancement: `set-photo linear-srgb` on the unaligned enhanced project, then `astromosaic mosaic`: masks for 5 panels, enhancement step with 5 entries reused and 0 built (the re-estimated masks gave the same keys), Align 5 of 5 anchored, composition export in 139 s in total. Without a photo profile the flow stops with "Assign a photo profile", as before R9.
- Halo check image for the owner: `output/r9-acceptance/halo_check.png`, two 1:1 ground-edge crops, plain against enhanced with one stretch. The enhanced crops show a pale rim and light patches along the ridge at the sky-ground mask edge, where the plain crops show none that can be told from the noise. Whether this is a BXT halo, NXT spreading across the mask edge, or the composition seam is not yet known; owner to judge, lead to investigate if confirmed.
- Owner halo verdict (2026-12-18): the pale rim along the ridge comes from stitching at the sky-ground edge, not from BXT or NXT. Recorded as [Q-073](questions_open_topics.md#q-073---pale-rim-along-the-ridge-at-the-sky-ground-stitch-edge) for later investigation and a fix; it no longer blocks R9. Q-072 item 8 updated.
- Owner decision (2026-12-19): a sky mask edit on an enhanced panel keeps the alignment current (R9.3 rule); design acceptance check 3 updated, Q-072 item 7 resolved. Left for R9: the P95 reading (owner), desktop against CLI export and the RC Astro notice (lead), then the merge into `main`.
- Owner decision (2026-12-19): the R9 link criterion reads the adjusted edge P95 per link, so it passes on `pano16` (largest rise 0.083 px). Q-072 item 4 resolved. Left for R9: desktop against CLI export and the RC Astro notice (lead), then the merge into `main`.

### 2026-12-19 - R9 Enhance tab in the inspector dock

- Changed (owner request): the right dock has *Panel* and *Enhance* tabs. The Enhance tab holds a compact *RC Astro* section (project-wide BXT and NXT settings that commit on edit, *Run*), an *Enhance selected panels* toggle for the rows selected in the panel table, which now allows multi-selection, and the selection's states. The Enhance Panels dialog is removed; Tools > Enhance Panels… opens the tab. A table refresh keeps a multi-row selection; filtered-out rows leave it. BXT sharpening strengths start at 0.25 when *Correct only* is turned off; correct-only stays the default. Commit `8c05edf` (agy coded, agy reviewed; the lead fixed two selection findings and two test findings).
- Checked: 103 targeted integration tests (inspector, panel, project window, enhance, RC Astro), the enhancement numerical tests, ruff clean, mypy 21 errors as on `main`.
- Not yet shown in the tab: the cache size estimate and why BXT skips a panel (Q-072 item 6).
- Next: beta 0.4.0b2 for the owner's check of the tab.
- Beta 0.4.0b2 built from a clean worktree of `1645a667bd8c368df806047a86c0709b4165995c` (`.tooling/desktop-0.4.0b2`, `poetry.lock`, catalog dr4-g10-1): `dist/AstroMosaic-0.4.0b2-windows-x64/AstroMosaic.exe` (SHA-256 `971778546A7DE7B368C88254320713403D55ECB4FF9ADCA45F5C5E7159F83A31`) and `dist/astromosaic-cli-0.4.0b2-windows-x64/astromosaic-cli.exe` (`54A94EED98BB50801AF473F29D5ADB2C89C7B597D39C103B4A2780C5FB816692`), each with `BUILD-INFO.json`. Packaged checks: CLI `--version` 0.4.0b2; the desktop starts with the title "Untitled — AstroMosaic 0.4.0b2 (Beta)". The Enhance tab itself was verified from source only; the owner checks it in the packaged desktop. The build script must run from Bash with its output sent to a file: from the PowerShell tool, PyInstaller's stderr lines stop it.

### 2026-12-19 - Enhance tab follow-ups and beta 0.4.0b3

- Changed (owner requests): the panel toggle is named *Use enhanced version*; *Run all* and a smaller *Run selected* replace *Run* (`EnhanceJob` passes indices to `enhance_project`); a gear in the RC Astro header opens Settings > RC Astro; Tools > Enhance Panels is removed. NXT defaults are denoise 0.6 with a separate color strength of 0.9 (new projects). Commits `576a82a`, `c40bfd3`, `4efecda`, `79e0172`.
- Fixed: enhancement progress restarted for each product and jumped at each panel, because product progress (0-1000) and the panel count shared one bar. `sub_context` maps nested steps onto one forward 0-1000 scale and stages carry the panel name (`b429f13`, with a test). The console now shows each panel's start, product times, reused panels, RC Astro warnings (now in `EnhanceReport`) and failure details; the status keeps the stage text (`08384ff`, `0f3cea4`).
- Added: an animated orbit indicator (pulsing star, orbiting planet with a trail) left of the job progress bar while a job or console command runs (`0f3cea4`).
- Checked: 147 targeted integration tests and the enhancement numerical tests pass; ruff clean; mypy 21 errors as on `main`. `test_desktop_commands.py::test_command_panel_runs_saved_projects_and_cleans_cancelled_exports` fails intermittently on this machine because its reference CLI export has a 20 s subprocess timeout; it fails the same way on the code before these changes.
- Next: beta 0.4.0b3 for the owner's check.
- Beta 0.4.0b3 built from a clean worktree of `0d4d5e5cd170b91ae4b7cbb4ed89efcc26429224` (`.tooling/desktop-0.4.0b3`, `poetry.lock`, catalog dr4-g10-1): `dist/AstroMosaic-0.4.0b3-windows-x64/AstroMosaic.exe` (SHA-256 `146AEE6B718AC1A4517FC4B1A8C247199C3A6DFFD32D9E29B88FD2C7A9795E63`) and `dist/astromosaic-cli-0.4.0b3-windows-x64/astromosaic-cli.exe` (`C67FFED20D82B08B9E7FA1B04E5061E7379D071B877665E0B9A8AFA05CD31B27`), each with `BUILD-INFO.json`. Packaged checks: CLI `--version` 0.4.0b3; the desktop starts with the title "Untitled — AstroMosaic 0.4.0b3 (Beta)". The Enhance tab changes, console lines and orbit indicator were verified from source; the owner checks them in the packaged desktop.

### 2026-12-19 - Enhance tab layout, activity indicator, and review of unreviewed R9 code

- Changed (owner requests on 0.4.0b3): the Enhance tab sets its minimum width from its content (it clipped at 264 px; now 336 px with the Windows font), the *Enhance with RC Astro* switch sits at the start of the RC Astro header, and the gear icon shows (the global tool button padding left it no room). The orbit indicator is larger, white, first in the status bar, shows a dot when idle, and animates for any background job: main job, console command, panel inspection, enhancement status, mask thumbnails, preview and scene detail (`41d3753`, agy coded; the lead fixed two reviewer findings: the activity timer stopped for good after a cancelled close, and a collapsed RC Astro section left the body out of the width).
- Reviewed (owner request): the agy reviewer read the R9 parts it had never seen. Core (`project_enhancement.py`, `storage/project.py`, the R9.3 and progress parts of `enhancement.py`): verdict block, six findings, all confirmed and fixed by the lead in `a91426e`: TIFFs with an unsupported ICC profile counted as linear so BXT could run on gamma-encoded samples; cache trim could half-delete a memory-mapped entry on Windows (now renamed first, skipped if in use); a Run selected trim could evict other panels' entries; progress stalled on skipped or reused panels; an attached FITS mask was keyed by the manifest fingerprint instead of the file; missing tests. agy wrote nine tests; five fail on the code before the fix. Desktop wiring (the lead's fixes after earlier reviews): seven findings confirmed and fixed by agy (`549b6f1`): filters and refreshes lost the selection or switched the current panel, the selection leaked into another project, an empty Run selected ran all panels, removing a panel left shifted badges, a cancelled close did not restart the status job, RC Astro settings could open during a job. One low finding is left: after a panel is inserted or removed before the current row, a refresh without an explicit row keeps the row number, not the panel.
- Checked: integration and numerical suites 1081 passed, 18 skipped (16 min); ruff clean on the changed files; mypy clean on the changed modules.
- Beta 0.4.0b4 built from a clean worktree of `b962615e5999aa06f63840e4c9c15fd8195affde` (`.tooling/desktop-0.4.0b4`, `poetry.lock`, catalog dr4-g10-1): `dist/AstroMosaic-0.4.0b4-windows-x64/AstroMosaic.exe` (SHA-256 `1B332D2C9FC82FC552B9A902B0ED7A98ED0596A2A4622C23C8F07BE86B7FABEC`) and `dist/astromosaic-cli-0.4.0b4-windows-x64/astromosaic-cli.exe` (`80C3E8E8630D928AACA0B9C714DFB70002B6B257B2973D850D086E0F6B96929D`), each with `BUILD-INFO.json`. Packaged checks: CLI `--version` 0.4.0b4; the desktop starts with the title "Untitled — AstroMosaic 0.4.0b4 (Beta)". The tab layout and the indicator were checked from source on the second monitor with the Windows font; the owner checks them in the packaged desktop.
- Next: owner check of 0.4.0b4; then desktop against CLI export (check 5), the RC Astro notice, and the merge into `main` with the owner's approval.

### 2026-12-22 - R9 closed: export comparison, RC Astro notice, Enhance tab notes

- Changed: the Enhance tab shows the estimated cache size (and how much is still to build) and why BlurXTerminator skips a selected panel (`78ceacb`, agy coded and reviewed; the lead fixed the size rounding). The package notices have a section naming RC Astro as an optional, separately licensed tool that is not included, and the 0.4.0 release notes are drafted in [docs/releases/0.4.0.md](docs/releases/0.4.0.md) (`64b5031`). The notices reach a package with the next build.
- Measured (acceptance check 5, `pano16`, code of 0.4.0b4 from source, enhancement entries reused from the cache): Run all, Align and composition export through the desktop window against `project enhance`, `align --save` and `project export` in the CLI. The saved projects are equal, and all 426,935,457 samples (21507 x 6617 RGB) are bit-identical. The scripts and outputs are in `output/r9-acceptance/check5`.
- Condition: both sides need the same ASTAP options. The desktop passes the ASTAP catalog from Plate Solve Settings to Align; without `--astap-catalog` the CLI matched against the bundled catalog only, and the export differed (median 0.8 at a level of 461). The desktop run also needs `OPENBLAS_NUM_THREADS=1`, which both programs set at start; a first script that skipped the desktop's start module differed in the last digits.
- Also: the source run and the packaged run of 2026-12-18 built bit-identical RC Astro entries for all five panels.
- Checked: full suite in five parallel shards: 1109 passed, 18 skipped; ruff clean, `poetry check --lock` clean. One shard first died with `0xc0000409`: the `_close` helper of `test_preview_settings_panel.py` deleted the window while a job was still being cancelled. The same crash occurs on `main` before R9 (6 of 8 runs under load). The helper now waits for the deferred close; 16 of 16 runs under the same load pass, and the shard passed in both reruns.
- Next: the owner's check of the Enhance tab, then Q-073 or the 0.4.0 release.

### 2026-12-22 - Pale rim along the ridge fixed (Q-073)

- Cause: sky that the mask labels ground was drawn with the ground tone. Details in [Q-073](questions_open_topics.md#q-073---pale-rim-along-the-ridge-at-the-sky-ground-stitch-edge). BXT, NXT, the alpha blend and the gap fill were not the source.
- Changed: `refine_labels` reassigns the band from the local sky and ground levels (stars and noise specks handled), `sky_corrected_mask` has a contrast floor, `GapFilledSource` trims the ridge blur. `EDGE_REFINE_MARK` is v4 and the gap provenance v3, so cached previews rebuild once; RC Astro cache keys use the saved mask and stay valid.
- Measured on `pano16` enhanced, full export (before the filters moved to OpenCV): gap fill 28,376 px instead of 33,899, tallest gap 79 px instead of 103 (baseline: the CLI export of the same day). No uncovered pixels in the two ridge windows. Cold `s4_sg` preview about 35 s against 31 s before; warm about 6 s for both.
- Checked: full suite in shards: 1117 passed, 18 skipped. In the first run, under heavy load, `test_enhance_panels_ui.py` failed one test and its process died; three reruns of the file and the rest of that shard passed. Cause not investigated. Ruff clean, mypy clean on the changed modules.
- Not checked: the desktop window and a packaged build.
- Merged into `main` on 2026-12-22 with the owner's approval. Next: a new beta; [Q-074](questions_open_topics.md#q-074---sky-and-rock-mislabelled-beyond-the-refinement-band) for what is left.

### 2026-12-22 - Beta 0.4.0b5

- Built from a clean worktree of `5088a578588dcd2fcc9afc492bbd438d4d55424e` (`main`, `.tooling/desktop-0.4.0b5`, `poetry.lock`, catalog dr4-g10-1): `dist/AstroMosaic-0.4.0b5-windows-x64/AstroMosaic.exe` (SHA-256 `5ED2E38317AFCA6D3B6A86E6B3F6C2865FE95D797D200EF0F2BA880C2FE5672E`) and `dist/astromosaic-cli-0.4.0b5-windows-x64/astromosaic-cli.exe` (`838EB26F2374CBCF69FD62466F0D8B0035E274A021F14983F52C9927B9259A41`), each with `BUILD-INFO.json`. New since 0.4.0b4: the ridge edge fix (Q-073), the Enhance tab's cache estimate and BXT skip note, and the RC Astro section in `THIRD_PARTY_NOTICES.md`.
- Packaged checks: CLI `--version` 0.4.0b5; the packaged CLI composition export of the enhanced `pano16` project is bit-identical to the source render in both ridge windows. The desktop, on the second monitor, opened the same project (title "enh.astromosaic — AstroMosaic 0.4.0b5 (Beta)"), showed the cache estimate in the Enhance tab and built the composition preview on the GPU in 22 s.
- Noted: the ridge fix also shifts the brightness fit a little. In the two windows rock is about 2.4% brighter and the sky median changes by up to about 1% per channel. Presumed cause, not isolated: the panel and ground gains are fitted on the reassigned pixels.
- Not checked: a BXT skip note in the package (no skipped panel in this project), Run all in the package, a clean machine.
- Next: owner check of 0.4.0b5, then the 0.4.0 release.

### 2026-12-22 - Release 0.4.0 prepared (RC Astro enhancement, ridge edge)

- **Changed:** Release notes completed, README and guide describe the optional RC Astro enhancement, version 0.4.0. Annotated tag `v0.4.0` on `b220803d2a808ad3052a08b7d8a308756d251e54`, local only. Bundles `dist/AstroMosaic-0.4.0-windows-x64/` (launcher SHA-256 `EF65E415291EB497FC01701699494A64F7F1AAA2A5B1CA1F37007EC50A2F831F`) and `dist/astromosaic-cli-0.4.0-windows-x64/` (`DBC1F77D4BFE2CBFE6BA5B1ECF0799C9F34211042DAE4E49680E163D582D9500`) with `BUILD-INFO.json`, build start 2026-12-22T22:24:56+03:00. `dist/release-0.4.0/` holds the three archives, `SHA256SUMS.txt` and `notes.md` (the GitHub text): source `412a1d77...`, desktop `434e9070...` (152 MB), CLI `fd352f78...` (120 MB).
- **Test fix:** `test_enhance_panels_ui.py` failed under load in 5 of 5 parallel runs. Its waits gave up after about 5 s and it did not wait for the thumbnail job; giving up deletes a window with a running job, the likely cause of the earlier process abort (the abort itself did not recur). The product defers its close until every job ends. With wall-clock waits 6 of 6 parallel runs passed.
- **Correction to the 0.4.0b5 entry:** the sky change against the old code is about 1% only in the open sky. Within about 40 px of the ridge many pixels change by more than 5%; those are the corrected edge. Farther out about 0.1% of the pixels do.
- **Checked (source, tagged commit):** 1117 passed, 18 skipped; lock check and Ruff clean; mypy clean in `src`, 23 errors in test files.
- **Checked (package):** CLI check; desktop check on CPU and OpenGL; versions; 10 catalog files, no FFmpeg, Tcl/Tk or RC Astro file; a 0.3.0 Sky + Ground project exported without RC Astro (90 s, other checks running); *Run selected* in the packaged desktop on an empty cache enhanced one panel in 34 s (BXT 13.8 s, NXT 12.3 s). Archives extracted to a new folder, checksums match.
- **Not checked:** clean machine (Q-065), CI on the unpushed commits, *Run all* in the package.
- **Next:** On the owner's go-ahead push `main`, wait for CI, then push `v0.4.0` and publish the GitHub release with `notes.md` and the archives.

### 2026-12-22 - Release 0.4.0 published

- The owner approved publishing. Pushed `main` (`f3ffc38`) and the annotated tag `v0.4.0` (`b220803`); published [AstroMosaic 0.4.0](https://github.com/Batu-98/AstroMosaic/releases/tag/v0.4.0) as Latest with the desktop, CLI and source ZIPs and `SHA256SUMS.txt`.
- **CI did not run:** GitHub Actions is disabled for the repository; the reason is not recorded. The owner chose to publish without it, and the release notes say so.
- **Checked:** the downloaded assets match `SHA256SUMS.txt`; the remote tag points to `b220803`; the release page's links into the repository open.
- **Not checked:** clean machine (Q-065), Linux CI.
- **Next:** Q-065 (code signing, clean machine), Q-072 items 2 and 3 (owner), Q-074. If Actions is turned on again, the tag build in `windows-build.yml` needs the star catalog, which a clean checkout does not contain.

### 2026-12-22 - Summit caps become ground (Q-074)

- **Changed:** Branch `q074-sky-to-ground`. The cell correction before the edge refinement works in both directions: sky cells as dark as the ground they join become ground, and a bright star no longer keeps a small ground patch in the sky. `sky_corrected_mask` is now `cell_corrected_mask`; the edge mark is `edge-refine-v5`, so cached panels with a mask are rebuilt once. Sky cells of user-edited masks are left alone (`shared_refiners(hand_masks=...)`).
- **Checked:** Full suite 1127 passed, 18 skipped; Ruff clean; mypy clean on the changed modules. Every changed cell group of `pano16` (87 cells) and `s4_sg` (85 cells) was viewed: rock or branches. The caps of panels 2 and 3 follow the real outline. All 20 patches returned by the star rule are sky with stars; on the lit trees of `panaroma1` 321 of 322 are, one cell is at the edge of a crown. In both ridge windows no pixel is uncovered, plain and enhanced, and the pale patch of the enhanced crop is gone.
- **Side effects:** The brightness fit shifts again: rock about 2% darker in the enhanced project, sky medians up to 0.5% (enhanced) and up to 2.6% in red (plain). Presumed cause, not isolated: the gains are fitted on the reassigned pixels. In the plain project small spots near the ridge switch between horizon fill and panel data; this is not visible at 1:1. The correction takes up to 1.3 s longer per panel, once per run.
- **Not checked:** a real dark cloud on a ridge (synthetic only), the desktop window, a package.
- Merged into `main` on 2026-12-22 with the owner's approval; not pushed. **Next:** the fix reaches the EXE with the next build.

### 2026-12-23 - Owner decisions, Actions and beta 0.4.1b1

- **Decided (owner):** NXT 0.6 with color 0.9 and BXT 0.25 are the defaults, BXT starts with *Correct only* off, and NXT is not offered on the export (Q-072). Q-045, Q-046 and Q-069 are closed; testing the GPU viewer on other cards is the new goal [R10](docs/core_base_update.md#r10--gpu-viewer-on-other-graphics-cards). R5b multiband blending comes next, before RAW import. Review: Q-047 resolved, Q-009 reduced to RAW import. Q-065 lists the signing options checked; Certum is recommended.
- **GitHub Actions:** Enabled again. CI is one Linux job that skips documentation-only changes; the Windows build starts by hand only and takes the star catalog from the 0.4.0 package. Actions updated to v7. First runs passed: CI 1105 passed, 40 skipped (10 min 24 s); Windows build with its CLI check (4 min).
- **Beta:** Built from a clean worktree of `ac332c3d1744789074199036e7b608294f93d62c` (`.tooling/desktop-0.4.1b1`, `poetry.lock`, catalog dr4-g10-1): `dist/AstroMosaic-0.4.1b1-windows-x64/AstroMosaic.exe` (SHA-256 `009900B9A030502AA882EEF3C479ED33C2415617A73E8EBE87E13C0AD88B9FDC`) and `dist/astromosaic-cli-0.4.1b1-windows-x64/astromosaic-cli.exe` (`1F530733B08BFB286A97DA974656CB221D37862AE79E1F4A4127F41434659EC8`), each with `BUILD-INFO.json`.
- **Checked (source, before the version commit):** Full suite 1127 passed, 18 skipped; Ruff and the lock check clean; mypy clean on `enhancement.py`.
- **Checked (package):** CLI check, desktop check on CPU and OpenGL, version 0.4.1b1 in the CLI and the window title. The packaged CLI enhanced, aligned and exported `pano16` with the new default and with *Correct only* (enhance 164 and 179 s, export 112 and 104 s, other checks running): both have 7 links. The ridge and star crops viewed show no halo, pale rim or flat-cut summit. Files in `output/b041b1` (not versioned).
- **Noted:** BXT at 0.25 changes little on `pano16`: star peaks rise by about 1 to 3% (median) against *Correct only*, with the same background noise.
- **Not checked:** the Enhance tab by hand in the package, a clean machine, CI on `ac332c3` (still running at the time of this entry). The workstation reported one monitor, so the desktop opened on the primary one.
- **Next:** Owner check of 0.4.1b1; design and build R5b multiband blending.

### 2026-12-23 - R5b multiband spike: no seam gain over Feather

- **Done:** A throwaway comparison on the sky layer, approved by the owner; no application code changed. Feather (current) against A (coarse tones blended in bands over the whole mosaic, fine detail from one panel) and D (the same coarse blend, fine detail averaged as now). Scripts, numbers and images are in `output/r5b-spike` (not versioned). D was added after the first `pano16` result.
- **Noise:** A raises it in the overlaps by 1.26-1.35 times on `pano16` and 1.39-1.72 times on `panaroma1`. D matches Feather.
- **Stars:** With A, peaks are 3-31% higher and sizes change by -5 to +1%. No doubled stars were seen with Feather in the crops viewed.
- **Seams:** The step at Feather's seams and frame edges is close to that of shifted control lines (`panaroma1` P95 7.0% against 7.0%, and 8.8% against 8.3%), so this measure cannot rank the methods and does not show that the 1% target is met. A and D have no lower P95 on the seams in either set.
- **Finding:** At extreme contrast `panaroma1` shows a dark pattern along the panel borders with every method, also without blending, and Feather shows it least. It is also faintly visible as dark blue patches near the horizon in a strong nightscape stretch (80% of the median sky subtracted). The tonal solve was active with non-zero vignetting and gradient terms, so the likely cause is what it leaves behind; this is not isolated. The spike did not apply the photo color profile that a photo export uses. See [Q-075](questions_open_topics.md#q-075---r5b-multiband-against-the-remaining-panel-pattern).
- **Tiles:** At native scale, one window per set built from four tiles equals the single-tile one exactly. A first `panaroma1` run on a 5,399 px wide output differed by up to 32 times the median sky at some pixel. Not investigated; Feather was not tested this way, so it may also concern the current reduced-size render.
- **Next:** Owner decision in Q-075.

### 2026-12-23 - Panel pattern measured against frame position (Q-075)

- **Decided (owner):** Multiband blending is shelved; Feather stays. The residual was measured first. No application code changed; scripts are in `output/r5b-spike` (not versioned).
- **Method:** Dense overlap samples (140,489 on `panaroma1`, 18,466 on `pano16`) corrected with the current tonal solution, then fitted against the position in the frame.
- **Result:** The residual follows the radius and differs by color. Relative to the frame center, the corner residual on `panaroma1` is red -8%, green -12%, blue +11%; on `pano16` it is +2%, -8%, +11%. This matches the dark blue patches. The solve uses one vignetting curve for all three channels.
- **Fix tried:** One curve per channel gives `panaroma1` corner values of 0.48, 0.42 and 0.71 (red, green, blue) against the shared 0.48. Held-out seam steps change little (P95 2.5, 2.3, 2.7% to 2.2, 1.8, 2.3%). In the image the dark columns stay and turn from blue to green, so this alone is not a fix.
- **One cause found:** Developing RAW to TIFF outside the application clips values below zero after the color matrix, which raises blue most where the signal is low. In the `panaroma1` TIFFs 12% of the blue samples at the center and 18% at the corner are 0. On one NEF the blue corner-to-center ratio is 0.57 without and 0.63 with the clip, against 0.51 for green, so the clip explains about half of the blue excess there.
- **Not explained:** The rest of the blue excess, and the dark columns that remain with a curve per channel. Star flux cannot settle it yet: only green is measured.
- **Tiles:** The difference between one and four tiles also occurs with Feather at a reduced output size. Each tile picks its own reduced image level, which changes stars and noise. The smoothed sky has a median difference of 0% in the two windows measured; a third window gave no value.
- **Next:** Owner decision in Q-075.

### 2026-12-23 - Camera RAW import design written

- **Decided (owner):** RAW import comes next. The RAW file stays the project source and is developed once into the cache.
- **Done:** [Design document](docs/superpowers/specs/2026-12-23-raw-import-design.md). No application code or dependency changed.
- **Checked:** Trial developments of one NEF, one ARW and a synthetic DNG keep values below black. Channel means of the camera files are within 1.0% of the mosaic, at 0.6-0.8 s per panel.
- **Next:** Owner review of the design, then the implementation plan.

### 2026-12-23 - Camera RAW design approved, implementation plan written

- **Decided (owner):** The RAW import design is approved.
- **Done:** [Implementation plan](docs/superpowers/plans/2026-12-23-raw-import.md) with eight tasks on branch `raw-import`. No application code or dependency changed.
- **Checked:** A small synthetic DNG with the D5300 name gives LibRaw the camera matrix, rotation and exposure data, so CI can cover the reader without camera files. LibRaw errors are not `ValueError`, so the reader converts them.
- **Next:** Owner review of the plan, then Task 1.

### 2026-12-23 - Camera RAW import started (Task 1)

- **Decided (owner):** The implementation plan is approved. agy Neon High also reviews the code the lead writes.
- **Done:** `rawpy` 0.28.0 added to the dependencies and lock file, [ADR-0045](docs/adr/0045-camera-raw-import.md), and a writer for synthetic DNG test files.
- **Next:** Task 2, metadata and development.

### 2026-12-23 - Camera RAW panels work from the CLI, both real sets run (Tasks 2-5)

- **Done:** RAW files open as linear sRGB panels, are developed once into the decode cache, and pass through preview, export, photometry, alignment and enhancement. `inspect` reports `camera_raw` and `camera_tested`; `project create` refuses an unusable RAW file.
- **Neon review:** It found real defects, now fixed and tested: Sky + Ground CPU, ground and detail previews failed or used the wrong scale for RAW; two in-process caches ignored the white balance; one bad file stopped a whole alignment; a damaged cache entry was deleted in place. The second review approved both parts. One small repair race it named was fixed afterwards, without a third review.
- **Files:** All 28 have the expected size, orientation, exposure and focal length, and the same SHA-256 before and after. At most 0.0006% of the developed samples are 0 (limit 0.01%). Channel means pass the 1.5% check on one file of each camera.
- **Development:** `panaroma1` takes 16.5 s for 23 files (limit 30 s), 2.2-2.9 s per file with several at once. Opening the set again develops nothing.

| Set | Source | Panels linked | Alignment P95 (px) | Align (s) | Export (s) |
| --- | --- | --- | --- | --- | --- |
| `pano16` | RAW | 5 of 5 | 0.60 | 37.6 | 63.3 |
| `pano16` | TIFF | 5 of 5 | 0.62 | 34.5 | 73.5 |
| `panaroma1` | RAW | 23 of 23 | 0.82 | 165.5 | 272.4 |
| `panaroma1` | TIFF | 23 of 23 | 0.81 | 202.1 | 267.0 |

- **Conditions:** The two `panaroma1` runs shared the computer with each other and with reviews, so their times are upper values. The RAW alignment time includes development on `pano16` only. The `panaroma1` exports need an output limit above the default 2 GiB; 16 GiB was set in the test projects.
- **Memory:** The working set peaks at 3.1 GiB (`pano16`) and 5.3 GiB (`panaroma1`) in RAW exports, against 2.1 and 1.7 GiB from TIFF. The private memory of the `pano16` RAW export peaks at 1.3 GiB; the rest is mapped cache files. Private memory was not measured on `panaroma1`. A repeated `pano16` export is bit-identical.
- **Q-075 repeated:** The blue corner residual falls from +12% to +7% on `panaroma1` and from +10% to +7% on `pano16`. Red and green stay the same on `panaroma1`. Dark areas lose their purple cast. Seam steps after the solve are P95 2.5% against 2.8% on `pano16` and 6.2% against 5.0% on `panaroma1`. [Q-075](questions_open_topics.md#q-075---r5b-multiband-against-the-remaining-panel-pattern)
- **Next:** Task 6, the desktop. The owner's comparison by eye, desktop against CLI exports and the packaged build are still open.

### 2026-12-23 - Camera RAW in the desktop, white balance and beta 0.5.0b1 (Tasks 6-8)

- **Done:** Add Panels, drag and drop and Relink accept camera RAW files and refuse unusable ones with the reason. One project-wide white balance for RAW panels, daylight or the as-shot values of one panel, in the CLI (`--raw-white-balance`) and in Mosaic Settings; the panel details name it. Only projects with an as-shot choice use manifest version 22. The packages name LibRaw, its source commit and the libraries in its DLL. New [guide section](docs/guide.md#camera-raw-panels).
- **Neon review:** It approved the white balance model and, in a second round, the packaging change and the guide. The first round found that the packaged CLI check never developed a RAW file; it now exports one and compares it with the source checkout. Findings on the desktop and white balance choice (agy's code) were fixed and tested without another review round.
- **Review still open (agy quota):** The new option `--raw-project` of `packaging/check-windows-desktop.py` (not in the packages, not committed yet), the fixes made after the desktop and white balance reviews, and the earlier fix of the decode cache repair race. These reviews come before a merge.
- **Same output everywhere:** With preserved tone, both real sets give bit-identical photo exports from the CLI, from the desktop, and from the CLI with an empty cache (`pano16` 21547 x 7144, `panaroma1` 18360 x 18396).
- **Checked (source):** Full suite in four parallel parts: 1254 passed, 18 skipped, 1 failed. The failure depends on the test order and also occurs with the source of `main` ([Q-076](questions_open_topics.md#q-076---a-desktop-test-fails-after-another-test-file)). Ruff and the lock check are clean. mypy reports 24 errors, none in a file this branch changes.
- **Beta:** Built from a clean worktree of `fd4328d5a3a76174441a80b427909e9f2f641b0e` (`.tooling/desktop-0.5.0b1`, `poetry.lock`, catalog dr4-g10-1): `dist/AstroMosaic-0.5.0b1-windows-x64/AstroMosaic.exe` (SHA-256 `5EE6F8C2BD895B671CDC8856A4493EA870C38F247C535C152E255B4D839034C8`) and `dist/astromosaic-cli-0.5.0b1-windows-x64/astromosaic-cli.exe` (`ACCFECEDC0D86229453550213019DAAC101A0B6E7C76DFA4388F07907B5F3361`), each with `BUILD-INFO.json`. Each package grows by about 3 MB.
- **Checked (package):** CLI check with a RAW file, desktop check on CPU and OpenGL, version 0.5.0b1 in the CLI and the window title. The packaged CLI reads one NEF and one ARW. The `pano16` RAW exports of the packaged CLI and desktop are bit-identical to the source export.
- **Checked (package, whole workflow):** The packaged CLI created a `pano16` project from the five ARW files, aligned it (5 of 5 placed, link P95 0.60 px, 46 s with development), anchored it with its own catalog and exported it. The source with the same catalog gives the same alignment and a bit-identical TIFF. The earlier source runs had no catalog, so their frame is not anchored and has another size.
- **Checked (as-shot white balance on real files):** Changing it keeps the alignment and develops nothing again. In the source desktop the open preview is dropped at once, and the export after a new preview is bit-identical to the packaged CLI export. The sky median changes from (7305, 4568, 3816) to (6079, 4316, 4575).
- **Not checked:** The new dialogs by hand, a clean machine, cameras other than the D5300 and A7R.
- **Next:** Owner: compare the RAW and TIFF exports by eye and decide on the merge. Lead: the open Neon reviews and the commit of the packaging check, then Q-076 and the cause of the corner residual in Q-075.

### 2026-12-23 - Beta 0.5.0b1 published

- **Decided (owner):** Merge and publish now, without waiting for the three open Neon reviews (agy quota).
- **Done:** Merged `raw-import` into `main` (`d797a05`) and pushed it. Pushed the annotated tag `v0.5.0b1` on `fd4328d5a3a76174441a80b427909e9f2f641b0e` and published the [pre-release](https://github.com/Batu-98/AstroMosaic/releases/tag/v0.5.0b1) with the desktop, CLI and source ZIPs and `SHA256SUMS.txt`. [Release notes](docs/releases/0.5.0b1.md)
- **Checked:** GitHub CI on the merge commit: 1230 passed, 43 skipped. The extracted archives match the checked packages, and the uploaded files have the recorded checksums. The release text names the missing clean-machine check, the open review and Q-076.
- **Next:** Lead: run the three Neon reviews when the quota resets; a confirmed defect in the application becomes 0.5.0b2. Then commit the packaging check, Q-076 and the corner residual in Q-075. Owner: try the beta and compare the RAW and TIFF exports.

### 2026-12-23 - Review of the RAW code by subagents, fixes for 0.5.0b2

- **Decided (owner):** The Neon reviews are cancelled; subagents review instead. The approved test files in `output/raw-import` were deleted (about 50 GB to 7.4 GB).
- **Found and fixed (branch `raw-review-fixes`):**
  - A cache entry with an empty or foreign pixel file was never repaired, so that panel failed until the entry was deleted. Entries are now flushed to disk before they are published, a short overlap with another reader or writer is waited out, and a damaged entry that stays in use sends the panel to a temporary folder.
  - With two RAW files of the same name, Mosaic Settings could show the wrong panel as the source of the as-shot values and ignore the choice of the other. The saved values are now their own "(current)" entry.
  - `session add` skipped the check for unusable RAW files. The inspector showed a white balance note for unreadable files.
  - The packaged desktop check of a RAW project now starts with an empty cache, requires a photo export and refuses an existing TIFF at the start.
- **Reviewed again:** Both subagents approved the fixes. Their last three small suggestions (find out before developing that an entry is in use, a test for the flush, no fixed entry count in the packaging check) were applied and tested without another round.
- **Checked:** RAW tests 78, 24 and 28 passed; before the last three changes also the desktop project, history, commands and guided workflow tests (32 passed). Ruff clean, mypy unchanged at 24 errors. 450 simultaneous repairs on Windows gave no error. The packaging check ran in-process on `pano16` before its last assertion was relaxed, and its export is bit-identical to a new CLI export.
- **Not checked:** The full suite and a package with these fixes; a real power loss.
- **Deferred:** RAW reads on the UI thread in Relink and Mosaic Settings ([Q-009](questions_open_topics.md#q-009---dual-fits-and-tiff-workflows-and-camera-raw-import)).
- **Next:** Owner: decide on 0.5.0b2. Then the full suite, version, package checks, merge and release.

### 2026-12-23 - Beta 0.5.0b2 published

- **Done (owner approved):** Merged `raw-review-fixes` into `main` (`e2eb87a`), pushed it and the annotated tag `v0.5.0b2` on `76a03442541e56e8760756c47ab4c505a457207b`, and published the [pre-release](https://github.com/Batu-98/AstroMosaic/releases/tag/v0.5.0b2) with the desktop, CLI and source ZIPs and `SHA256SUMS.txt`. 0.4.0 stays Latest; 0.5.0b1 stays available. [Release notes](docs/releases/0.5.0b2.md)
- **Build:** `dist/AstroMosaic-0.5.0b2-windows-x64/AstroMosaic.exe` (SHA-256 `F87C2A7058B609AC8AD69D221721F1BA97F3471E516445E1009305FDF6FB5D80`) and `dist/astromosaic-cli-0.5.0b2-windows-x64/astromosaic-cli.exe` (`2DEDB0696E4ACD8C720F301DF6F2B98B1F7DDCE0CD093081815F87AF7BF683A8`), from the clean worktree `.tooling/desktop-0.5.0b2`, each with `BUILD-INFO.json`.
- **Checked (source):** Full suite in five parallel parts: 1261 passed, 18 skipped. The two files of Q-076 were in different parts, so its failure did not appear; Q-076 stays open. GitHub CI on the merge commit: 1236 passed, 43 skipped.
- **Checked (package):** CLI check, desktop check on CPU and OpenGL, version in the CLI and the window title. Desktop and CLI developed `pano16` from its ARW files with empty caches and gave bit-identical TIFFs; after a cache file was emptied on purpose, the CLI repaired it and gave the same TIFF. Archive contents match the packages, and the uploaded files have the recorded checksums.
- **Not checked:** A clean machine, `panaroma1` with this build, the dialogs by hand.
- **Next:** Owner: try 0.5.0b2 and compare the RAW and TIFF exports. Lead: Q-076, RAW reads on the UI thread (Q-009), the corner residual (Q-075).

### 2026-12-23 - RAW relink in the background, Q-076 resolved

- **Changed (branch `ui-raw-reads-q076`):**
  - Relinking a camera RAW panel checks the file in a background job that can be cancelled. A file with another size or time is still refused at once. A refused RAW file is now reported in the status line and the Command Panel, as for Add Panels, not in a dialog.
  - Add Panels and Relink refuse to start while another job runs. A plate solve can start while the file dialog is open; the new job would have replaced it.
  - A panel picked in the preview replaces the selection even while Ctrl or Shift is held ([Q-076](questions_open_topics.md#q-076---a-desktop-test-fails-after-another-test-file)).
- **Corrected:** The earlier note that OK in Mosaic Settings pauses for 0.2-0.5 s was too general, also in the 0.5.0b2 notes. After the panel inspection the values are in memory; the call took 0.5 ms with two ARW files. It reads the file on the UI thread only if OK is chosen before the inspection has reached that panel. That case is left as it is.
- **Measured (two Sony A7R ARW files, local disk):** The Relink call blocked the window for 154 ms before and 20 ms after.
- **Checked:** Every desktop test file in five parallel parts: 225 passed, 11 skipped, with `test_phase10_workspace.py` and `test_desktop_project_history.py` run in both orders. New tests fail without the fixes, except the one for Mosaic Settings, which guards the present behavior. Ruff clean, mypy unchanged at 24 errors.
- **Not checked:** The full suite, a package, a slow or network drive, an independent review. The agy quota was used up, so the lead wrote the code.
- **Next:** Owner: decide on the merge. Lead: the corner residual (Q-075).

### 2026-12-24 - Full suite passed, `ui-raw-reads-q076` merged

- **Decided (owner):** Merge and push when the full suite passes, then start Q-075.
- **Checked:** All 151 test files in seven parallel parts on `f5142e4`: 1265 passed, 18 skipped. `test_desktop_project_history.py` ran before `test_phase10_workspace.py` in one process, the order that failed before Q-076.
- **Not checked:** A package with these changes, a slow or network drive, an independent review.
- **Next:** Lead: check GitHub CI on the merge commit, then the corner residual (Q-075).

### 2026-12-24 - Cause of the corner residual found (Q-075)

- **Scope:** Measurement with scripts in `output/q075` (not versioned) on the saved overlap samples of `pano16` and `panaroma1`, RAW and TIFF. No application code changed.
- **Cause 1, noise bias:** The solve minimizes the absolute difference of two corrected panels. Noise makes a smaller correction look better. On synthetic samples with a true corner value of 0.40, the fitted value was 0.42, 0.48 and 0.62 at 3, 6 and 9% scatter on the `panaroma1` geometry. Dividing the difference by its expected noise gave 0.39-0.41 there.
- **Cause 2, one curve for all channels:** With the noise-weighted difference the channels still need different curves. Corner values for red, green and blue on RAW: `panaroma1` 0.40, 0.37, 0.48; `pano16` 0.30, 0.27, 0.34. A synthetic set with one true curve gave no such difference, except where the strong blue gradients of the one-curve fit met the gradient prior; on the real sets blue stays weaker than green also with free gradients.
- **Independent check, panel centers:** Vignetting is 1 at the center and the gain is gray, so the correction should hardly change the color there. Median change of blue against green:

  | Set | Now | Noise-weighted, one curve | Noise-weighted, curve per channel |
  | --- | --- | --- | --- |
  | `panaroma1` RAW | 11.5% | 21.2% | 3.3% |
  | `panaroma1` TIFF | 17.5% | 56.5% | 2.0% |
  | `pano16` RAW | 20.0% | 29.2% | 2.3% |
  | `pano16` TIFF | 24.6% | 38.1% | 3.0% |

- **Seams:** With a curve per channel, the held-out difference between overlaps with the most unequal radii falls from up to 10% to 2.6% or less. The seam steps change little and not only for the better: P95 of `pano16` RAW red 1.9% to 2.4%, `panaroma1` RAW blue 2.8% to 3.1%, `panaroma1` RAW green 2.4% to 1.7%.
- **Pictures:** `output/q075/pano16-now-vs-new.jpg` and `panaroma1-now-vs-new.jpg`. The purple ends of `pano16` disappear; the horizon of `panaroma1` turns from gray-blue to yellow-green.
- **Rejected:** Fitting the ratio of the panels (not stable on noisy samples), the noise-weighted difference with one curve (stronger blue tint), and a constant pedestal per camera channel (center color off by about 10%). Fitting in camera RGB instead of linear sRGB makes little difference.
- **Not settled:** Star colors on `panaroma1` agree in direction at mid radius (blue against green 1.09 +- 0.03) but not at the corner (1.02 +- 0.06, sky 1.15). `pano16` has only 270 star pairs, and they point the other way. The dark columns remain unexplained.
- **Next:** Owner: decide on the change of the solve (Q-075).

### 2026-12-24 - Tonal solve with a curve per channel (Q-075)

- **Decided (owner):** Change the solve as recommended. Merge and beta are separate decisions.
- **Changed (branch `q075-tonal-curves`):** Differences are divided by the local level, each channel has its own vignetting curve and its own sky unit, in the CPU and OpenGL renderers. Curves may fall to 0.15 (before 0.3), because `pano16` green reaches 0.26, and may be 2% uncertain at the corner (before 1%). Stored solutions are solved again (`tonal-v3`); project files are unchanged. [ADR-0046](docs/adr/0046-vignetting-per-channel.md)
- **Checked (solver):** On the saved samples of all four sets it gives the curves of the trial within 0.004. New tests cover recovery with 3-8% scatter and three different curves (fails with the former difference), the Jacobian, and samples around zero.
- **Checked (real exports):** `pano16` and `panaroma1`, RAW and TIFF, from the same projects as before, in `output/q075/export`. The purple tint at the ends of `pano16` and in the trees is gone. Between the RAW and TIFF exports, the spread of the blue against green ratio over the frame falls from 0.25 to 0.20 on `pano16` and from 0.56 to 0.45 on `panaroma1`.
- **Seam steps, P50 / P95 / largest, before and after:**

  | Set | Before | After |
  | --- | --- | --- |
  | `pano16` RAW | 1.4 / 2.5 / 2.8% | 2.2 / 3.0 / 3.1% |
  | `pano16` TIFF | 1.8 / 2.8 / 3.0% | 2.0 / 2.7 / 2.8% |
  | `panaroma1` RAW | 2.4 / 6.2 / 14.0% | 2.3 / 5.6 / 14.3% |
  | `panaroma1` TIFF | 2.0 / 5.0 / 19.7% | 1.8 / 4.9 / 15.2% |

- **Checked (source):** All 151 test files in seven parallel parts: 1268 passed, 18 skipped. Ruff clean, mypy unchanged at 24 errors. OpenGL tests on the graphics card: 44 passed, 1 failed; the failure is older than this change ([Q-077](questions_open_topics.md#q-077---an-opengl-layer-view-test-misses-its-limit-slightly)). The CPU and OpenGL comparison with three different curves passes.
- **Not checked:** A package, the desktop by hand, Sky + Ground sets with this solve beyond the automatic tests, an independent review.
- **Next:** Owner: compare the exports and decide on the merge.

### 2026-12-24 - Beta 0.5.0b3 published

- **Done (owner approved):** Merged `q075-tonal-curves` (`52bcf26`) and `release-0.5.0b3` (`e526e71`) into `main`, pushed them and the annotated tag `v0.5.0b3` on `f6c8ab1857bac5fe2030cdb40f825838c2d12501`, and published the [pre-release](https://github.com/Batu-98/AstroMosaic/releases/tag/v0.5.0b3) with the desktop, CLI and source ZIPs and `SHA256SUMS.txt`. 0.4.0 stays Latest; the earlier betas stay available. [Release notes](docs/releases/0.5.0b3.md)
- **Build:** `dist/AstroMosaic-0.5.0b3-windows-x64/AstroMosaic.exe` (SHA-256 `88180B167CB101B24E6292854542AABC695FD1517999DDFD99CA2A9AEA7DDE5D`) and `dist/astromosaic-cli-0.5.0b3-windows-x64/astromosaic-cli.exe` (`C4A3AE38EFAA0142ED806BC9614593D9AA48B557ECDE662C4ECC4F5181304D32`), from the clean worktree `.tooling/desktop-0.5.0b3`, each with `BUILD-INFO.json`.
- **Checked (source):** The full suite ran before the version commit on the same application code (1268 passed, 18 skipped). GitHub CI on `e526e71`: 1243 passed, 43 skipped. The CI run of `52bcf26` was cancelled by the next push.
- **Checked (package):** CLI check, desktop check on CPU and OpenGL (RTX 4070), version in the CLI and the window title. The packaged CLI exports of `pano16` and `panaroma1` from RAW are bit-identical to the source exports of Q-075; desktop and CLI agree on `pano16`, also after a cache file was emptied on purpose. Archive contents match the packages, and the uploaded files have the recorded checksums.
- **Not checked:** A clean machine, the background relink by hand in the package, an independent review of the solver change.
- **Next:** Owner: try 0.5.0b3 on both sets. Lead: the dark columns at panel borders (Q-075), Q-077.

### 2026-12-24 - Dark columns explained (Q-075)

- **Scope:** Measurement only, scripts in `output/q075/col` (not versioned); no application code changed. Each panel of `panaroma1` (RAW and TIFF) was rendered alone on one Mercator grid with its frame position, and the corrections of the former and the released solve were applied to the same pixels. With the released terms this agrees with the renderer (median 0.15%, P95 1.7%).
- **Measure:** The part of the sky brightness that repeats with the eight panels of a ring and is brightest at their centers. Rows near the horizon, green, RAW / TIFF; the last column is red, green, blue on the TIFFs:

  | Correction | Green | TIFF, RGB |
  | --- | --- | --- |
  | Before Q-075 | 2.7 / 3.0% | 2.1, 3.0, 1.1% |
  | Curve per channel, former difference | - / 1.4% | 2.2, 1.4, 5.9% |
  | One curve, relative difference | 0.3 / 0.6% | -0.2, 0.6, -0.1% |
  | Released (0.5.0b3) | -0.5 / -0.3% | -0.2, -0.3, 1.1% |

  Other spacings, which show the real sky, have about 0.7% in green and 0.9% in blue over all rows. The ring of six panels above shows no ripple near the horizon either (0.5% or less).
- **Cause:** The former curve left green 9-11% too dark at 0.7-0.9 of the corner radius and 20% at the corner. Neighbours in a ring meet at equal radius, so both are equally dark along the seam: their difference there was only 0.3-0.4%, while the ripple was 3%. Only overlaps with unequal radii see the error, and the noise bias weakened exactly those.
- **Correction to earlier entries:** "The dark columns stay" described a trial with a curve per channel and the former absolute difference. It was repeated for the released solve without a new measurement and is wrong there. The 0.5.0b3 release notes carried it too; the sentence was corrected on GitHub and in the repository (owner approved), the tag and the files are unchanged.
- **What stays:** A broad dark band at one side of the horizon. It spans more than two panels and does not repeat with the panel ring, so it is most likely real sky between light domes; this was not checked separately.
- **Consequence:** Seam steps cannot show this kind of error. A later change of the tonal solve needs this ripple measure as well.
- **Not checked:** `pano16` with this measure; its single row of five panels has no closed ring.
- **Next:** Owner: look at `panaroma1` in 0.5.0b3. Then close Q-075.

### 2026-12-24 - Ghosted trees on panaroma1 (Q-078)

- **Report:** The owner sees doubled, half-transparent trees on `panaroma1` in 0.5.0b3. The columns of Q-075 are accepted for now, so Q-075 is closed.
- **Cause:** A *Simple* render of the same window shows the same ghosts. Panels are placed by their stars, and the 23 frames span 18 minutes, in which the sky turns 4.5 degrees. This is Q-055; *Sky + Ground* is the remedy, but it failed on this set.
- **Fixed (branch `ground-ghosting`):**
  - The horizon gap fit stopped with "cannot reshape array of size 0" when a tile at the horizon had no sky sample. In 0.5.0b3 this blocks *Sky + Ground* on this set.
  - Three neighbour pairs did not link, so the ground fell into two groups and panel 6 left a black hole. The ground is now solved close to one measured drift axis ([ADR-0047](docs/adr/0047-ground-drift-axis.md)); panels 1-13 form one group.
  - The ground set ran a brightness fit with star measurements whose result the sky set replaced. It is skipped now.
- **Checked:**
  - The found drift agrees with the file times within 0.2 degrees on all 13 panels, although the solve does not use them.
  - The whole horizon of `panaroma1` (RAW, 5400 px wide) shows single trees, no hole and no step at the former group borders, looked at by eye.
  - `pano16-denoise`: ground solution unchanged; the composition is bit-identical with and without the skipped fit.
  - Preparing the `panaroma1` layers took 32 s with a partly filled cache; the first run before the fix took about 8 minutes while other jobs ran. Not a clean comparison.
  - Full suite in five parts, four of them at once: 1275 passed, 18 skipped, 1 failed. The failure (`test_command_panel_runs_saved_projects_and_cleans_cancelled_exports`) is a time limit missed under that load; its file passes alone (3 of 3).
- **Not checked:** The desktop viewer, a package, the TIFF set, an independent review. `pano16-denoise` has no clear axis, so the new solve is tested on one real set only.
- **What stays:** Small patches of sky in the automatic ground masks above some crowns; panels 16 and 23 have too little ground to link; near trees can stay 10-20 px apart at full resolution.
- **Next:** Remove the sky patches from the masks, then the owner's approval for the merge and a beta.

### 2026-12-24 - Sky patches above the crowns (Q-078)

- **Changed:** Two kinds of patches near the crowns of `panaroma1` in *Sky + Ground* are gone.
  - Light and dark patches were sky labelled as ground. The mask estimate took every cell below 0.6 of the median sky level as dark ground, and vignetted corners of this lens lie at 0.41-0.62. A cell now also has to be darker than the sky level fitted at its place.
  - The render-time correction of automatic masks looked only a few cells deep and needed ground nearby. It now goes on inward from the new edge, and gives a region back to the ground when its level steps at the edge, as haze does. Masks painted by hand are not touched.
  - Colored smudges came from the horizon gap fill, which took its color from specks of sky between branches. It now needs open sky (a quarter of the smoothing kernel).
  - The cache mark of refined edges is now `edge-refine-v6`; without it a cache of 0.5.0b3 could have shown the old labels.
- **Checked:**
  - Both sets were rendered again after the new mark; the pictures are bit-identical.
  - `panaroma1`, masks estimated again and ground solved again: whole horizon at 5400 px looked at by eye, the patches seen before are gone. The new estimate only removes ground cells (panels 3, 4, 5 and 8 mainly) and adds none. Panel 23 loses its mask: it shows sky only, and its 289 ground cells were vignetted corners.
  - `pano16-denoise`: estimated masks and ground solution unchanged. 0.084% of the pixels of the 5400 px view change by more than 2% of the level, at the lone tree and the ridge bushes; no difference seen by eye.
  - A first version of the estimate cut a bough off the lone tree of `pano16`; smoothing was the cause and is out. A test keeps such a bough.
  - New tests fail without their rule (corner, gap color, step at haze); the bough test guards a mistake made on the way and passes with the old code.
  - Full suite in parts, all passed; one part ran out of its time limit and its remaining files were run again on their own. `test_real_composition.py` included (8 min). Ruff clean; mypy 24 errors, none in the changed files.
  - The mask correction takes about 0.5 s longer per panel on `pano16`.
- **Not checked:** The desktop viewer, a package, an independent review.
- **What stays:** Very faint halos at two crowns; two small gray-blue spots of sky between the lit trees and the trees beside them (smaller than before); the tip of one red-lit crown in panel 3 counts as sky; two small areas of sky between branches in panel 12 stay ground. Saved projects keep their masks until these are estimated again; the render-time correction already removes most patches there.
- **Next:** The owner's look at the picture, then approval for the merge and beta 0.5.0b4.

### 2026-12-25 - Beta 0.5.0b4 built, publication paused

- **Owner:** Approved the merge, the push and the publication of 0.5.0b4 (2026-12-25), then asked to pause and go on the next day. The condition given to the owner: `panaroma1` is checked in the desktop and in the package first; a problem goes back to the owner before publishing.
- **Done:** Merged `ground-ghosting` (`d4ee705`) and `release-0.5.0b4` (`d923112`) into `main` and pushed them. Release commit `f00240b2d56685b7552faa77d98c3bdadada1e17` (no tag yet). [Release notes, now for 0.5.0b5](docs/releases/0.5.0b5.md)
- **Build:** `dist/AstroMosaic-0.5.0b4-windows-x64/AstroMosaic.exe` (SHA-256 `AC409EA4F26E350991B80EF2988CFBE8ED39C4EA91EF063B8FEAD519988D7B17`) and `dist/astromosaic-cli-0.5.0b4-windows-x64/astromosaic-cli.exe` (`296B9BA696BE34F5476952644E27C01FDBD923F253E4CAA27FD9F2E9F4694718`), from the clean worktree `.tooling/desktop-0.5.0b4`, with `BUILD-INFO.json`. The three ZIPs and `SHA256SUMS.txt` are in `dist/release-0.5.0b4`.
- **Checked:** GitHub CI on `d923112`: 1261 passed, 43 skipped. Package: CLI check, desktop check on CPU and OpenGL (RTX 4070), versions, launcher checksums, archive contents. Desktop and CLI exports of `pano16` from RAW are bit-identical to each other and to the export of 0.5.0b3.
- **Not finished:**
  1. Desktop on `panaroma1`: add the 23 RAW files to a new project, Align, *Composition* preview (`output/ghost/deskmain.py`, about 10 minutes). Adding, the ground check and the mask estimate ran; Align was not reached. The earlier stops came from the script (no main guard for worker processes), not from the application.
  2. Packaged CLI on `panaroma1` in *Sky + Ground*: export `output/ghost/sg3-small.astromosaic` with `--layer composition --tone preview` and compare with the source export `output/ghost/pan-src.tif`. The run was stopped on purpose.
- **Next:** Finish 1 and 2; fill in the open line in `output/ghost/verification.md` and run `output/ghost/notes.py`; tag `v0.5.0b4` on the release commit, push the tag, publish the pre-release with `--latest=false`, record it and push.
- **Noted:** *Auto Sky Mask* renews one panel at a time and marks it as edited; the desktop has no action that renews all automatic masks of a saved project. A project saved in *Sky + Ground* mode without masks aligns the sky only and shows no hint.

### 2026-12-25 - Desktop missed the ground of three panels, 0.5.0b4 held back

- **Found:** The planned desktop check of `panaroma1` (23 RAW files added to a new project). The desktop gave masks to 11 panels, the CLI to 14: panels 1, 8 and 16 stayed *Sky* although they show trees, so their trees would be drawn with the stars. Cause: when panels are added, the desktop checks a 128 px thumbnail for one dark horizon (`suggest_foreground`, since Phase 3D) and trusted its "sky-only"; the CLI lets the mask estimate decide. The check itself did not change since 0.5.0b3.
- **Done:** Branch `desktop-ground-check`, `66f7c22`: in *Sky + Ground* mode the desktop also runs the mask estimate on panels that only the quick check called sky (`may_hide_ground`). Panels set to *Sky* by hand and panels with a mask are left alone. If the quick check finds no ground in any panel, a new project still starts in *Simple* mode.
- **Checked (source):** The new test fails before the fix and passes after it (add and mode switch). `test_desktop_sky_ground.py` 34 passed; the 31 other test files of the window and the *Sky + Ground* pipeline 262 passed, 3 skipped; Ruff clean, mypy 24 errors as before. The desktop on `panaroma1`: masks on 14 panels, all equal to the ones of the CLI, ground of panels 1-13 placed, *Composition* preview on OpenGL; the horizon drawn from that project shows no doubled trees and no patches above them.
- **Checked (package 0.5.0b4):** The *Sky + Ground* export of `sg3-small` from the packaged CLI is bit-identical to the source export.
- **Not checked:** The full suite and CI on this branch; a package with the fix.
- **Next:** With the owner's approval: merge, push, build the next beta with this fix, repeat the package checks, publish.

### 2026-12-25 - Beta 0.5.0b5 published

- **Done (owner approved):** Merged `desktop-ground-check` (`8a23f3a`) and `release-0.5.0b5` (`ee317ed`) into `main`, pushed them and the annotated tag `v0.5.0b5` on `def4a5dd1f6a89e7451001f7dd59ef05ec6742f0`, and published the [pre-release](https://github.com/Batu-98/AstroMosaic/releases/tag/v0.5.0b5) with the desktop, CLI and source ZIPs and `SHA256SUMS.txt`. 0.4.0 stays Latest. 0.5.0b4 has no tag and no release; its local folders stay in `dist/`. [Release notes](docs/releases/0.5.0b5.md)
- **Build:** `dist/AstroMosaic-0.5.0b5-windows-x64/AstroMosaic.exe` (SHA-256 `B393CE6620DD517811588294C8B5EE3964D4821CB1E56E5D1F1E5FC8A4FE8330`) and `dist/astromosaic-cli-0.5.0b5-windows-x64/astromosaic-cli.exe` (`881230EC54E1DBCA82FE310679E2F360F43B4DD9B765EA5D1A4F0B8D27D7FFF6`), from the clean worktree `.tooling/desktop-0.5.0b5`, each with `BUILD-INFO.json`.
- **Checked (source):** Full suite on the release commit: 1288 passed, 18 skipped. GitHub CI on `ee317ed`: 1263 passed, 43 skipped. Ruff clean, mypy 24 errors as before. The desktop run on `panaroma1` is in the entry above.
- **Checked (package):** CLI check, desktop check on CPU and OpenGL (RTX 4070), version in the CLI and the window title. The real EXE was driven through its Command Panel with panels 1, 2 and 8 of `panaroma1`: all three became *Sky + Ground*; the 0.5.0b4 EXE left 1 and 8 as *Sky*. The *Sky + Ground* export of `sg3-small` is bit-identical to the source export; desktop and CLI agree on `pano16` from RAW, and it is unchanged since 0.5.0b3. Archive contents match the packages, and the uploaded files have the recorded checksums.
- **Not checked:** A clean machine, Align of all 23 panels in the packaged desktop, an independent review.
- **Next:** Owner: try 0.5.0b5 on `panaroma1` in a new project. Possible follow-ups: one action that renews all automatic masks of a saved project; a hint when a *Sky + Ground* project has no masks; the mode of a new project when the quick check finds no ground.

### 2026-12-25 - GPU test crash investigated (Q-050)

- **Changed:** Records only; no application or test code.
- **Found:** The trace of 2026-11-30 shows automatic garbage collection on the main thread inside Qt's event handling. The collected garbage holds no valid OpenGL object, which rules out the earlier assumption. Since `52cfcb2` (2026-12-09) the desktop and the tests do not collect there any more. That is the likely remedy, not a proven one.
- **Checked:** About 200 native runs of the old commit `352ec1f` (plain, forced and random collection, debug allocator) and about 70 of `ee317ed`: no crash. The last 32 plain runs of `ee317ed` all passed. Earlier parallel runs on both commits sometimes failed the keyboard focus check in `test_sky_viewport.py`; several test windows were open at once, so another window probably took the focus.
- **Not checked:** Why the old code no longer crashes; the packaged application.
- **Next:** [Q-077](questions_open_topics.md#q-077---an-opengl-layer-view-test-misses-its-limit-slightly), the open OpenGL layer view test.

### 2026-12-25 - OpenGL layer view test fixed (Q-077)

- **Changed (branch `q077-layer-view-test`):** `test_viewport_paints_each_layer_view_of_a_layered_scene` compares each screen pixel with the range of the CPU values around it (3 x 3) instead of allowing 1% of all pixels to differ. Test only; the application is unchanged.
- **Found:** The GPU blend matches the CPU when both read the same cache level. The scene of a close view starts at the 2x level, so its ridge can lie one raster pixel from the CPU preview; this follows from the smaller decode cache of `74ec410`.
- **Checked:** The correct drawing has no pixel outside the range. The test fails, as it should, for four drawings broken on purpose: no blend (43 pixels), one row shifted (90), a blend three times too wide (636), sky instead of the composite (845). With the old limit of 212, the missing blend counted 214, less than the correct drawing with 227. Native OpenGL test files on the RTX 4070: 86 passed. Ruff clean; the reviewer approved.
- **Not checked:** The full suite, because only this native test changed; other graphics cards.
- **Next:** Owner: approve the merge.

### 2026-12-25 - Renew Automatic Masks in the desktop

- **Done (owner approved the feature):** Branch `renew-masks`. **Panel → Renew Automatic Masks** estimates the automatic masks of all panels again in *Sky + Ground* mode, as one undoable edit, and also covers panels that an earlier version wrongly left as *Sky*. Masks the user edited or attached and panels set to *Sky* by hand stay. The summary names the changed panels and asks for *Align*. The agy coder wrote the wiring; the lead reviewed it and changed the summary. [Guide](docs/guide.md)
- **Fixed with it:** The desktop reported "Sky masks failed" when a mask was made but carried a hint to check it. Only panels without an estimate count as failed now; the hint stays in the status line.
- **Checked (source):** Four new tests; the 32 test files of the window and the *Sky + Ground* pipeline 294 passed, 9 skipped, before a last wording change, after which the new tests ran again. Ruff clean, mypy 24 errors as before. An old `panaroma1` project (masks and ground of 0.5.0b3 time) in the window: 8 masks changed in 90 s and all 23 panels equal the masks of a new project; the ground turned stale; Align placed panels 1-13 and opened the *Composition* preview.
- **Before the merge (with Q-077 from `main`):** Full suite in the worktree 1269 passed, 41 skipped, most of them for real data that only the main checkout holds; those files run there after the local merge and before the push.
- **Not checked:** A package, an independent review.
- **Next:** The owner approved the merge and push; the action reaches the owner with the next beta.

### 2026-12-25 - Small open items (Q-041, Q-042, Q-057, Q-071)

- **Done (branch `small-items`, asked for by the owner):** Projects open and recent projects are checked in background jobs ([Q-041](questions_open_topics.md#q-041---slow-project-storage-can-block-desktop-input)). The export review disables formats over the output limit ([Q-042](questions_open_topics.md#q-042---export-review-checks-the-output-byte-limit-after-confirmation)). A new sky alignment makes the ground solution stale ([Q-057](questions_open_topics.md#q-057---ground-solution-staleness-does-not-follow-the-sky-solution)). Plate Solve Settings takes a star catalog folder and shows the catalog in use ([Q-071](questions_open_topics.md#q-071---r8-follow-up-items) item 2). [Q-070](questions_open_topics.md#q-070---gaia-dr4-and-bright-star-data-license-for-a-bundled-catalog) was already delivered and is closed. The agy coder wrote the desktop parts, the lead the ground key and the size calculation.
- **Measured:** The BXT default (0.25, *Correct only* off) on `pano16` passes the per-link criterion on the four links it shares with the plain run; link 1-2 is lost and 2-3 is new ([Q-072](questions_open_topics.md#q-072---r9-rc-astro-enhancement-open-items) item 3). Files: `output/q072-bxt-default/` (not versioned).
- **Checked (source):** Full suite in the worktree, in five parallel parts: 1288 passed, 41 skipped, most of them for real data that only the main checkout holds. Ruff clean, mypy 24 errors as before. The reviewer found one defect in the opening job (its end handler also ran on progress signals); it is fixed.
- **Not checked:** A package, a disconnected network drive, the new dialogs by eye, the skipped real-data files.
- **Next:** The owner approved the local merge into `main` and deferred capture time (Q-071 item 3). Real-data files run in the main checkout after the merge; the push waits for the owner.

### 2026-12-25 - Wrong focal lengths and unlinked panels (Q-071)

- **Done (branch `q071-focal-search`, asked for by the owner):** Align checks the focal length of each lens group on the bundled catalog and links the group again when the value was wrong (`alignment/focal_search.py`). A wide sky panel without star links joins the anchored frame by its saved plate solve or its star pattern (`alignment/place_panels.py`); panels that solve one by one also replace a frame that could not be anchored. The Align summary names a corrected focal length; the project keeps the value it was given. The CLI report has `focal_search` and `unlinked_panels`. Wide catalog cones are read about ten times faster with identical stars. [ADR-0043](docs/adr/0043-wide-field-pattern-anchors.md), [Q-071](questions_open_topics.md#q-071---r8-follow-up-items)
- **Before:** Links absorbed values up to about 1.25 times too long. Dead Tree and `pano16` already stayed without a sky position at 0.8 times the true value, and most real sets did at 0.65 and 1.5 times.
- **Checked on real panels, focal length:** Dead Tree (20 mm), Milky Way Tree (35 mm), `pano16-denoise` (24 mm) and Test1 (50 mm) with 0.5 to 2 times the true focal length, from saved star lists: every run of a set found the same focal length (within 0.1 %), anchored and fitted the same lens as with the right value. The first version trusted the links when they agreed and missed Dead Tree at twice the value; every group is checked now. The `align` command with 0.65, 1.5 and 2.0 on Dead Tree, 0.65 and 2.0 on Milky Way Tree and 1.5 on `pano16` ended within 0.03 px of the right run's catalog P95. The search takes 0.2-0.8 s when the value is right and 2-26 s when it is wrong.
- **Checked, false solutions:** 84 searches with mirrored, shuffled and random star fields (about 266,000 poses): none accepted, highest log-odds 7.4 against the limit of 20.7.
- **Checked on real panels, unlinked panels:** The links of one panel at a time were removed. 15 of 17 panels returned (Dead Tree 4, Milky Way Tree 2 of 3, `pano16` 5, `panaroma1` 4 of 5), at a median of 0.1-2.3 px from the full solution (largest corner offset 7.4 px). Milky Way Tree panel 1 and `panaroma1` panel 1 have no usable star pattern and stay unplaced. Without any link, all panels of the four smaller sets except Milky Way Tree panel 1 formed a frame, with corner offsets of 2-18 px. A project of `pano16` panels 1, 2 and 5, where 5 overlaps nothing, aligned, saved, reopened and exported with panel 5 across a gap.
- **Unchanged results:** With the right focal length the `align` reports of the four sets equal those from before the change.
- **Checked, whole flow on real projects:** `align --save` with the ground stage on Dead Tree (1.5 times the focal length) and `pano16` panels 1, 2 and 5; the ground results equal those of `main` (all four panels placed; none for `pano16`, whose panels share no accepted ground link). WCS export of the project with the gap, composition export of Dead Tree. In the desktop window (offscreen): open, Align, the summary with the corrected focal length, the sky preview with the gap, Panel Links and closing. The composition preview of Dead Tree asks for a brightness scale; `main` does the same with the right focal length.
- **Checked, merged `main` (`79c6d48`):** The real-data tests: 196 passed, 13 skipped.
- **Checked (source):** Full suite on the final code in five parallel parts (197 s): 1317 passed, 41 skipped, the native OpenGL files among them. The two real-data align tests of the main checkout, run against this branch before the narrow-field change below: 2 passed. A field below 8° is not searched, so telephoto projects lose no time. Ruff clean, mypy clean on `src`. The agy coder wrote the first tests; the reviewer's findings (saved solves of unanchored frames, links across groups, cancellation, a weak test, missing tests) are fixed.
- **Not checked:** A package, the desktop by eye on a real screen, `panaroma1` with a wrong focal length. When no panel can be verified (clouds), the search may add up to 45 s to each Align and the unlinked panels up to 30 s. An unlinked panel is not sent to ASTAP; plate solve it and run Align again. A missing focal length still has to be entered, and two anchored groups of several panels are not merged; only the larger one is drawn.
- **Merged (2026-12-25):** The owner approved the merge into `main` and the push. Q-071 is resolved.
- **Next:** Carry the change in the next Windows beta and check it from the package.

### 2026-12-25 - Preview window and panel pictures

- **Reported (owner):** The program closes and opens again when Build Preview finishes, and the panel list shows no pictures after a project is opened.
- **Cause, window:** Qt (since 6.4) recreates a shown window when its first OpenGL widget is added, and the preview made that widget with the first frame. On the native platform `main` hides the window and gives it a new window ID; no crash is involved.
- **Cause, pictures:** Only panels with a saved mask were read, and the pictures appeared only when all were read: on `panaroma1` 14 of 23 panels, all at once after 8.7 s.
- **Done (branch `preview-window-thumbnails`):** The viewport makes the OpenGL page before the window opens. It first checks that a context can be made and otherwise stays with the CPU preview; without that check a computer without OpenGL would show a white window. Every panel is read, and each picture appears as soon as it is ready, without refreshing the rest of the window. The status bar counts them (*Building panel list previews… 5 / 23*, asked for by the owner). The panel table asks for a new size when its rows grow. Added panels are still read once, by the foreground check.
- **Checked:** On a real project in the native window the window ID stays the same through the first preview. `panaroma1`: first picture after 0.8 s, all 23 after 17 s (files in the disk cache). The agy coder wrote the first version of the pictures; the reviewer found the table size defect.
- **Known limit:** With 14 pt text in the smallest window the wrapped status text leaves 3 px less than one picture row.
- **Decisions (owner):** Midtones and the display tone stay in the side panel (Q-067, resolved). No Certum certificate for now (Q-065, deferred). The PixInsight TIFFs are linear (Q-054, next action with the lead). No per-panel *Stale* badge (Q-072, resolved). Remaining ghosting is noted in Q-078, slow pan and zoom on OpenGL in Q-081 for later.
- **Checked (source):** Full suite in five parallel parts (211 s): 1325 passed, 42 skipped. The native OpenGL tests on their own: 70 passed. Ruff clean, mypy clean on `src`.
- **Not checked:** A package, a computer without working OpenGL (simulated only).
- **Merged (2026-12-25):** The owner approved the merge into `main` and the push.
- **Next:** Carry the change in the next Windows beta. Lead: the linear profile assignment of Q-054.

### 2026-12-25 - Starligner review and panorama reference draft (Q-079, Q-080)

- **Changed (documents only, asked for by the owner):** Added the [Starligner review](docs/starligner-review.md) and a [design draft](docs/superpowers/specs/2026-12-25-panorama-reference-design.md) for placing frames on a finished panorama, proposed as stage R11. Opened [Q-079](questions_open_topics.md#q-079---align-frames-to-a-finished-panorama) for it and [Q-080](questions_open_topics.md#q-080---stacking-support) for stacking, which the owner expects to come. The plan and the ADRs are unchanged until the owner approves.
- **Found in the code:** Star detection reads only the green channel of RGB files, so H-alpha in red is not seen. PNG, JPG and 8-bit TIFF are not accepted. The lens model has no cylindrical or equirectangular projection, so a finished panorama needs a new kind of output grid.
- **Checked:** Links and headings of the new texts, and the code points named in the draft. The Starligner facts come from its website.
- **Not checked:** Starligner itself was not run. Nothing in the draft has been tried on images; the recommended approach depends on a spike.
- **Next:** Owner: choose the approach and the order of Q-079 and Q-080, and supply a PTGui panorama and an H-alpha set.

### 2026-12-25 - H-alpha blend added to the panorama reference draft (Q-079)

- **Changed (documents only, asked for by the owner):** The [design draft](docs/superpowers/specs/2026-12-25-panorama-reference-design.md#55-h-alpha-blend) now blends H-alpha into the panorama's red channel with an adjustable strength, as stage R11.2; the later stages moved by one. The [Starligner review](docs/starligner-review.md) names the preview's blend mode and level controls, which it had left out, and says that blending is left to a photo editor.
- **Checked:** The Starligner guide pages were searched for blending; links and stage numbers of the changed texts.
- **Not checked:** The blend formula and its level matching have not been tried on images. No local set has H-alpha frames.
- **Next:** Owner: approve or change the draft, and supply an H-alpha set with its color panorama.

### 2026-12-25 - Panorama spike R11.0 (Q-079)

- **Done (branch `panorama-reference`):** The owner approved the design; it is stage [R11](docs/core_base_update.md#r11--finished-panorama-as-a-reference) of the plan. Throwaway code (deleted after the measurement, with its test panoramas) placed finished panoramas on the sky from their stars alone. No application code changed.
- **Measured on real exports of `pano16` and `panaroma1`:** Eight of ten were solved with the right projection, among them an 8-bit JPEG with ground and a 360° wide equirectangular image. The fitted projection lies within 0.13-0.48 px median and 0.20-0.89 px P95 of the true mapping; the limits are 1 and 3 px. A measured displacement on top fits unseen stars better (P95 0.4-1.0 px) but overshoots where stars are sparse, so the full-size `pano16` misses the true grid by 3.06 px P95 with it. With a known stitching error of up to 12 px added, both full-size sets were solved, at 0.75 / 2.55 and 0.49 / 1.80 px. Two mirrored and two random star fields gave no solution. [Table and limits](docs/superpowers/specs/2026-12-25-panorama-reference-design.md#61-spike-result-2026-12-25)
- **Not solved:** A wide Panini image of `pano16` and a Mercator image of `panaroma1` that reaches the pole.
- **Not checked:** A panorama from another program, noise or star reduction, a third set, placing a frame on the panorama, the H-alpha blend. The search was tuned on the two sets it was measured on.
- **Decision:** Go for approach A. R11.3 still depends on a panorama from another program. R11.1 does not need the solver, because its panoramas carry a WCS.
- **Merged (2026-12-25):** The owner approved the merge into `main`. Documents only, so no application tests were run.
- **Next:** Owner: approve the start of R11.1; supply a panorama from another program and an H-alpha set. Lead: ADR and plan for R11.1.

### 2026-12-25 - Old builds and branches removed

- **Decision (owner):** Keeping the three newest versions is enough, and unneeded folders are cleaned up when a task is finished. The rule is in [AGENTS.md](AGENTS.md) and in the `windows-beta-handoff` skill.
- **Deleted, builds:** All 15 `desktop-*` build folders in `.tooling/`; versions 0.4.0, 0.4.1b1, 0.5.0b1 and 0.5.0b2 in `dist/`; the release files of 0.1.0, 0.2.0, 0.4.0, 0.5.0b1 and 0.5.0b2. About 23 GB in total. Paths to these folders in older entries no longer exist.
- **Deleted, Git:** 21 local and 11 GitHub branches and all extra worktrees. Only `main` is left.
- **Checked before deleting:** The branches and the source commits of the builds are in `main`. The release zips had the same SHA-256 as the files on GitHub. The `dist/` program folders held no files added after the build.
- **No copy left:** The packages of 0.2.0b1, 0.3.0b1, 0.4.0b2 to b5 and 0.4.1b1 were never published. They can be built again from their commits.
- **Deleted, test output (approved by the owner):** `q075`, `r9-acceptance`, `b041b1`, `raw-import`, `q072-bxt-default`, `r6a_cli3`, `r5b-spike`, `r7-check` and `q074` in `output/`, 77 GB. Older entries and Q-072 to Q-075 may still name files in them. `ghost` (Q-078) and the `r0-baseline` folders stay.
- **Next:** Clean up in the same way after the next beta.

### 2026-12-25 - Beta 0.5.0b6 published

- **Done (owner approved):** Pushed `main` and the annotated tag `v0.5.0b6` on `92361dfa7adfb63819b2fa2e5a472836d756d263`, and published the [pre-release](https://github.com/Batu-98/AstroMosaic/releases/tag/v0.5.0b6) with the desktop, CLI and source ZIPs and `SHA256SUMS.txt`. 0.4.0 stays Latest. The owner's desktop shortcut points to the new version. [Release notes](docs/releases/0.5.0b6.md)
- **Build:** `dist/AstroMosaic-0.5.0b6-windows-x64/AstroMosaic.exe` (SHA-256 `DF427965DB2BEBBF0B9E332B9108AE241C82EC0BD82F8A76E5E3D624E7610C14`) and `dist/astromosaic-cli-0.5.0b6-windows-x64/astromosaic-cli.exe` (`D7C45376AC26272C5E87FDA81CEE82E2FA0E55D82BAC220F7CBDB489C8AB9E4B`), from a clean worktree, each with `BUILD-INFO.json`.
- **Fixed on the way:** `packaging/check-windows-desktop.py` expected a project to open at once; it now waits for the background job. The first build (`1b2e6ff`) was discarded, so tag, packages and check come from one commit.
- **Checked (source):** Full suite on the tagged commit in five parallel parts: 1348 passed, 19 skipped. Ruff clean, mypy clean on `src`.
- **Checked (package):** CLI check; desktop check on CPU and OpenGL (RTX 4070); versions in the CLI and the window title. The real EXE kept its window through the first preview of `pano16` from RAW, where 0.5.0b5 replaced it, and showed the panel pictures and the counter for 23 panels. Align with 36 mm instead of 24 mm found 24.7 mm, equal to the source result. Archive contents match the packages.
- **Not checked:** In the package: Renew Automatic Masks, unlinked panels, the catalog folder setting. A clean machine; an independent review.
- **Cleaned up:** 0.5.0b3 in `dist/`, the build worktree, and 19 Poetry environments of deleted build folders (about 11 GB; 18 of them older, approved by the owner). The skill now removes the build environment too.
- **Next:** Owner: try 0.5.0b6. Lead: the linear profile assignment of Q-054; later the slow preview (Q-081) and the remaining ghosting (Q-078).

### 2026-12-25 - Acceleration infrastructure report (Q-081, Q-082)

- **Measured:** The slow preview of Q-081 on `panaroma1` with OpenGL. The longest wait is the full rebuild after turning the sky (43–46 s in CAR, blank for 33–35 s). Frame times rise because panel positions are recalculated on the CPU for every frame and because Python jobs compete with the window.
- **Changed direction (owner):** No single fixes; a larger infrastructure update for the preview, Align and export. The program must keep working on the CPU without interruption where the acceleration is not supported.
- **Added:** [Acceleration infrastructure report](docs/acceleration-infrastructure-report.md) with the evidence, three approaches, OpenCL against `wgpu`, stages and open decisions. It recommends approach B; nothing is approved.
- **Parked:** Branch `q-081-preview-speed` with `e2aed39` (masks and gap fits kept in memory) and uncommitted viewer and window edits.
- **Checked:** `e2aed39`: 72 targeted tests passed. Report: links and quoted numbers.
- **Not checked:** The uncommitted edits, any speed gain, and the current time split of Align and export; the owner asked for no new measurements now.
- **Next:** Owner chooses approach A, B or C (Q-082). Then the design of stage 1.

### 2026-12-25 - Approach B chosen, test plan drafted (Q-082)

- **Decided (owner):** Approach B: saved results and separate processes, viewer, Align, then GPU compute only behind a measured gate. The tests must be reliable and short.
- **Added:** A [test plan](docs/acceleration-infrastructure-report.md#test-plan) with three levels. Quick tests count repeated work instead of measuring time, a fixed window scenario uses the five real panels of `pano16-denoise` (`s4_sg`), and `panaroma1` is used once per stage. Stage 2 now includes screen tiles on the CPU for PCs without a supported GPU.
- **Not checked:** The time goals of the test plan. No tests were written or run.
- **Next:** Owner reviews the test plan. Then the design of stage 1.

### 2026-12-25 - Design of acceleration stage 1 drafted (Q-082)

- **Decided (owner):** The short test plan is accepted.
- **Added:** The [design of stage 1](docs/superpowers/specs/2026-12-25-saved-steps-and-preview-worker-design.md): view-independent results saved on disk, the first mask pass in parallel, the picture kept during a rebuild, and preview work in one separate process with a fallback to the window's process.
- **Found while reading the code:** Native detail and exports repeat the mask correction too. When the decode cache exceeds its limit, `trim` deletes the stored tonal solutions before any image entry; the design moves them out of that folder.
- **Changed:** The target for a complete preview after turning the sky is 20 s instead of the 10 s first proposed, because the remaining steps take about 18 to 21 s.
- **Checked:** An advisor review of the draft; its corrections are in the document. A project, a camera and the output geometry can be sent to another process.
- **Not checked:** Any speed or memory figure of the design. No product code was written.
- **Next:** Owner approves or changes the design. Then the implementation plan.

### 2026-12-26 - Implementation plan of acceleration stage 1 (Q-082)

- **Decided (owner):** The design of stage 1 is approved.
- **Added:** The [implementation plan](docs/superpowers/plans/2026-12-26-saved-steps-and-preview-worker.md): ten tasks from the failing scenario to a beta, with a pause point after Task 6.
- **Changed:** The design is corrected where the code answered a point differently; the plan lists these decisions.
- **Checked:** The plan against every section of the design, and an advisor review. No tests were run, because no product code was written.
- **Next:** Owner approves the plan. Task 1 then parks the unfinished edits on `q-081-preview-speed`, starts `acceleration-stage-1` from `main` and measures the baseline.

### 2026-12-26 - Preview scenario and baseline of acceleration stage 1 (Q-081, Q-082)

- **Decided (owner):** Work on the plan starts on the branch `acceleration-stage-1`.
- **Added:** `tools/preview_scenario.py` opens a copy of a project in the real window, turns the sky, changes the projection and one mask, drops the GPU scene, and opens the project again. It counts computed steps and blank time and never saves the project.
- **Baseline `s4_sg` (old code with counters, OpenGL):** 72 s, 1 passed, 12 failed. Turning the sky took 13.8 s, 11.0 s of it blank, and computed all five masks, gap fits and edge settings again. So did the projection change and opening the project again.
- **Baseline `s4_sg` (CPU):** 894 s, 0 passed, 13 failed. Every preview computed each mask twice. Turning the sky took 230 s, 114 s of it blank.
- **Baseline `panaroma1` (OpenGL):** Turning the sky took 54 s, 47 s of it blank; the projection change 56 s and 47 s; one changed mask 84 s and 75 s; opening again 72 s and 66 s. Peak memory 3.5 GB. Opening: 12 s until the preview started, the first picture after 73 s, complete after 82 s.
- **Found:** After a lost GPU scene the old window did not rebuild the preview: the signal's reason did not fit the slot (`TypeError`), so the step ran into its limit of 300 s.
- **Not checked:** The CPU and `panaroma1` runs shared the PC with tests, so their times are too long; the counts are exact. An earlier quiet run took 43-46 s for turning the sky. The frame time while panning during a rebuild could not be measured, because the view was blank. The mask step of the two `s4_sg` runs is not valid; the tool was corrected afterwards.
- **Next:** The same scenario with the new code.

### 2026-12-26 - Saved steps and kept picture, Tasks 2 to 6 (Q-081, Q-082)

- **Added:** Masks, gap fits, edge settings and tonal solutions are saved on disk and reused. The first mask pass works on several panels at once. The window keeps the last picture during a rebuild, with the titles *Updating*, *Updating, previous settings shown* and *Outdated*.
- **Fixed on the way:** A lost GPU scene now rebuilds the preview. The CPU preview of a RAW *Composition* no longer fails at the size limit of the photo TIFF; on `panaroma1` it always did.
- **Measured on `panaroma1` (OpenGL):** 15 of 15 checks passed, never blank, no mask or gap fit computed again after turning the sky, a projection change or opening again; one changed mask computes one panel. Pan P95 during a rebuild 12.9 ms. First mask pass 7.9 s (limit 10 s). Peak memory 3.2 GB (3.5 GB before). That run came before the fix of the CPU preview, and its lost-GPU check counted a failed preview as finished, so that check is not proven on `panaroma1`.
- **Target missed:** A complete preview after turning the sky takes 34 s with panning meanwhile; the job alone takes 25.5 s. The limit is 20 s. `fit_ground_tone` takes 17.8 s of it, because it renders every ground panel in the current view.
- **Checked:** `s4_sg` with OpenGL 15 of 15. Exports with an empty store, a filled store and without a store equal the old code in every pixel and in the alpha file. All 19 real masks are unchanged. A real drag on the second monitor. Targeted desktop tests and 64 native OpenGL tests passed.
- **Not checked:** `s4_sg` with `--cpu`: stopped after 12 minutes without a result when the owner paused. The lost GPU scene on `panaroma1` with the corrected check. The full test suite, which runs at the end of the stage.
- **Known limit:** Without OpenGL the first *Composition* picture of `panaroma1` takes about 257 s; screen tiles on the CPU belong to stage 2.
- **Next:** Run the CPU scenario on a quiet PC. Then make the ground tone fit independent of the view, as the owner decided on 2026-12-26 ([Q-082](questions_open_topics.md#q-082---acceleration-infrastructure-for-preview-align-and-export)), before Tasks 7 to 10. Nothing is pushed or merged.

### 2026-12-26 - Ground tone, preview process and acceptance of stage 1 (Q-081, Q-082)

- **Decided (owner):** Where the user looks must not change the data.
- **Changed:** The ground tone is fitted on its own grid and saved. Turning the view changed the former gains on `panaroma1` by 38 % (median); now they stay the same. At the saved view the new gains differ from the old ones by 1.6 % (median) and at most 7.6 % on `panaroma1`, and by 0.4 % and 1.7 % on `s4_sg`.
- **Added:** Previews, native detail and detail grids run in a second process. The window takes over when that process fails twice. The package check ends the process once and looks for leftovers.
- **Fixed after two reviews:** Quick drags one after another, undo, a projection change or a declined close during a rebuild lost a drag or brought it back. A cancelled grid job could end a healthy preview process. Ground panels without any shared sky panel got a brightness fit in the user's view.
- **Measured on `panaroma1` (OpenGL, process on):** 21 of 21 checks passed at `d290d00` with nothing else running. The first mask pass comes from an earlier commit of the same day. Earlier runs beside other work gave up to 12.4 s after a turn.

| Check | Before | Required | Now |
| --- | --- | --- | --- |
| View blank after turning the sky | 47 s | Never | Never |
| Complete after turning the sky | 54 s | 20 s | 8.6 s |
| Complete after a projection change | 56 s | - | 10.2 s |
| Complete after one changed mask | 84 s | - | 28.0 s |
| Complete after opening again | 72 s | - | 24.7 s |
| Steps computed again after a turn or a projection change | All | 0 | 0 |
| Masks computed after one changed mask | All | 1 | 1 |
| First mask pass | 23.5 s | 10 s | 7.9 s |
| Pan during a rebuild, P95 | Not measurable | 33 ms | 8.0 ms |
| Peak memory | 3.5 GB | Not set in time | 5.3 GB |

- **Process on and off:** Same pictures in every step both modes run, and about the same times: 8.6 s and 10.2 s after a turn, 10.2 s and 10.3 s after a projection change. The process is not a clear gain in speed.
- **Memory:** The peak comes from the CPU preview after a lost GPU scene, which failed in the old version. It is similar with the process off (5.1 GB). The limit was not set before the new value was known, as the design asked.
- **Measured without a GPU (`s4_sg --cpu`, process on, `d290d00`):** 18 of 18 checks passed in 1085 s, including an ended process. After turning the sky the first new picture takes 78 s and the complete one 159 s (230 s in the old version, which passed none of 13 checks). The old picture stays and can be moved meanwhile.
- **Checked:** `s4_sg` with OpenGL 21 of 21. Exports of `s4_sg` with the store off, empty and filled are equal in every pixel and in the alpha file. Package check from the source checkout with CPU and OpenGL.
- **Not checked:** Other graphics cards. The changed ground brightness of projects in which no panel shows both sky and ground.
- **Known limits:** After a lost GPU, `panaroma1` needs 83 s for the first picture and 109 s for the complete one. Without a GPU, previews of large sets still take minutes. A lost process that fails twice hands its job to the window, so a crash in the calculation itself could still close the window.

### 2026-12-26 - Local beta 0.5.0b7

- **Built:** `dist/AstroMosaic-0.5.0b7-windows-x64/AstroMosaic.exe` (SHA-256 `E55F85B2C7B84C9F93A887A0E29A42FC5AA3B02588049F1A8FF4F74CF5043AB9`) and `dist/astromosaic-cli-0.5.0b7-windows-x64/astromosaic-cli.exe` (`5F814FE2F974C93FF7699DF0C1CF2B18DD823DE7A90ADADE0FAFEF2679A16DCC`) from a clean worktree at `687fd7b55b63f96cf156f58ac22f169f45544362`, each with `BUILD-INFO.json`. [Release notes](docs/releases/0.5.0b7.md)
- **Checked (source):** Full suite on `e097a22` in nine parallel parts: 1505 passed, 16 skipped. The build commit adds only records, the version and the release notes. Ruff clean on `src` and `tests`; mypy shows the same 24 errors as before this stage.
- **Checked (package):** CLI check; desktop check on CPU and OpenGL (RTX 4070), including an ended preview process. The real EXE shows the version in its title, stays open when its preview process is ended, and leaves no process after closing. `tools/preview_scenario.py` in the packaged runtime on `s4_sg`: 21 of 21 checks, and the same pictures as the source build in every step. For that run QtTest was added to a copy of the package.
- **Not checked:** `panaroma1` in the package; a clean machine; other graphics cards. The real EXE was not operated by hand with a project.
- **Changed after the build:** Only records and the release notes; the notes in the repository are newer than the build commit.
- **Kept:** 0.5.0b4 stays in `dist/` until the owner has tried 0.5.0b7, because it was never published.
- **Next:** Owner: try 0.5.0b7 and decide about the merge into `main`. Then the design of stage 2, the viewer.

### 2026-12-26 - Acceleration stages 2 to 4 (Q-081, Q-082)

- **Asked (owner):** Complete the whole plan without further questions, note what comes up, and watch what other programs use during the tests.
- **Stage 2, viewer:** The scene keeps the panel positions, so pan and zoom do not calculate them again. The CPU preview of *Composition* and *Ground* reads the reduced panel levels. The planned tile cache, the separate tone step and the single image path were left out, because the measured speed is within the target without them.
- **Stage 3, Align:** Star detection, pair matching and ground features run in up to eight processes. Stars and ground features are saved for each panel. [ADR-0049](docs/adr/0049-align-in-processes.md)
- **Stage 4, export:** Closed without GPU compute. A GPU that costs nothing would make the export of `panaroma1` about 1.4 times faster; the gate is 1.5. [ADR-0050](docs/adr/0050-no-gpu-compute-for-export.md)
- **Fixed, an older defect:** The native detail of *Composition* and *Ground* ignored a photo profile that was assigned to TIFF files without one, and had the wrong brightness.
- **Fixed after one independent review:** A ground file that changed during Align was used without a message. Some damaged saved results stopped Align at every run. More than 61 workers, or a pool that cannot be made, ended the job. RAW files without a developed copy did not count against the memory limit. A process lost at the wrong moment could block Align for good.

| `panaroma1`, quiet PC | Before | Required | Now |
| --- | --- | --- | --- |
| Align with the star catalog, whole command | 200 s | - | 70 s, again 50 s |
| Align without the catalog | 183 s and 207 s, both beside other work | 60 s | 48.4 s |
| Align again | As the first time | 40 s | 28.0 s |
| Pan and zoom, slowest P95, ZEA / CAR | 47.9 ms / not measured | 33 ms | 23.1 / 25.8 ms |
| Overview without a GPU | About 257 s | - | 13.8 s |
| First picture after a lost GPU | 83 s | - | 2.6 s |
| Complete after turning the sky | 8.6 s | 20 s | 8.5 s |
| Peak memory of the scenario | 5.3 GB | - | 3.0 GB |
| Export, 273 megapixels | 246 s | - | Unchanged |

- **Without a GPU, `s4_sg`:** Overview 186 s before, 2.9 s now, 33.6 s with empty caches. The scenario takes 57 s instead of 1085 s. The picture now equals the one of the GPU path, so it differs slightly from the former CPU picture.
- **Checked:** Full suite in nine parallel parts on `6900298`: 1549 passed, 16 skipped. 72 native OpenGL tests. Placements of `panaroma1` and `s4_sg` identical to the old code; for the last code the ground features came partly from the store. Scenarios: `s4_sg` 21 of 21 with OpenGL and 18 of 18 on the CPU, `panaroma1` 21 of 21. Ruff clean; mypy shows the same 24 errors as before.
- **Load of other programs (12:10 to 14:00):** Above 30 % of the processor for about 20 minutes in all: speed tests of `Timelapse_Stacker` (up to 87 %), tests of `RollformStudio_v2` (up to 33 %) and Windows Defender (up to 38 %). Memory and the GPU were never short. One test missed its 30 s limit once under this load and passed when repeated. The numbers of the table were measured on a quiet PC unless marked.
- **Not checked:** Other graphics cards, larger screens, a PC with little memory, a real project with `ASTROMOSAIC_DECODE_CACHE=off`.
- **Known limits:** Pair matches are not saved; a second Align of `panaroma1` spends about 16 s there. A process that is ended while it develops a RAW file with the cache off leaves a temporary folder. Reading takes more than half of the calculation time of an export; a faster export has to start there.
- **Next:** Owner: try 0.5.0b8, agree to close stage 4, and decide about the merge into `main`.

### 2026-12-26 - Local beta 0.5.0b8

- **Built:** `dist/AstroMosaic-0.5.0b8-windows-x64/AstroMosaic.exe` (SHA-256 `E85FFC92F2352F716A36E274834CECAA91C2CC0ABE65219FC88C7EC2CF00DE25`) and `dist/astromosaic-cli-0.5.0b8-windows-x64/astromosaic-cli.exe` (`5AA60E6D61787172CD775CA535457EAF534370FE809D8BED147B7D457E677D8A`) from a clean worktree at `690029812ae176ea6e7013b1af6c46f4a33914ff`, each with `BUILD-INFO.json`. [Release notes](docs/releases/0.5.0b8.md)
- **First build discarded:** Align ended with an error in the package, because the package has no version of SEP to read. The source tests could not show this. The package check now runs Align and counts its processes; it failed on that build and passes on this one.
- **Checked (package):** CLI check; desktop check on CPU and OpenGL (RTX 4070). Align of `panaroma1` with the packaged CLI: nine processes, none left, 2.4 GB, and the same report as the old code. Align through the packaged window, with the real launcher as worker: cancelled after 0.4 s, then 23 of 23 panels placed in 68 s with ten processes, no worker left. The real EXE shows its version, survives the end of its preview process and closes with exit code 0.
- **Not checked:** `tools/preview_scenario.py` in the package; a clean machine; other graphics cards. The real EXE was not operated by hand with a project.
- **Changed after the build:** Only records, the release notes and the decision records.
- **Kept:** 0.5.0b4 to b6 stay in `dist/` until the owner decides, because 0.5.0b4 was never published and 0.5.0b7 is not confirmed.
- **Next:** Owner: try 0.5.0b8 and decide about the merge into `main`.

### 2026-12-26 - Acceleration stages 1 to 4 merged into `main` (Q-081, Q-082)

- **Changed:** The owner approved the merge. `acceleration-stage-2`, which contains `acceleration-stage-1`, is merged into the local `main` as `2335bd7`. Both branches are deleted. Nothing is pushed.
- **Checked:** `main` had no commits of its own since the branch started, and the merged tree is identical to the branch. Source, tests, packaging and lock file are identical to `690029812ae176ea6e7013b1af6c46f4a33914ff`, where the full suite passed and from which 0.5.0b8 is built. The tests were not run again.
- **Open:** The owner has not yet confirmed that stage 4 closes without GPU compute, tried 0.5.0b8, or decided about the older betas in `dist/` and the branch `q-081-preview-speed`, which holds two commits that are not in `main`.
- **Next:** Owner: try 0.5.0b8 and decide the open points.

### 2026-12-26 - Stage 4 closed without GPU compute (Q-082)

- **Changed:** The owner agreed to close stage 4. [ADR-0050](docs/adr/0050-no-gpu-compute-for-export.md) is accepted, R12 is complete and Q-082 is resolved. Only records changed.
- **Open:** Q-081 stays open until the owner has tried pan and zoom in 0.5.0b8. The older betas in `dist/` and the branch `q-081-preview-speed` wait for the owner.
- **Next:** Owner: try 0.5.0b8.

### 2026-12-26 - Panel list without a vertical scroll bar

- **Reported by the owner (0.5.0b8):** The panel list of `data/panaroma1/panaroma1.astromosaic` shows no vertical scroll bar, and its panels are *Sky (manual)* instead of having automatic masks.
- **Cause of the scroll bar:** The rows grow when the first picture arrives, and Qt kept the scroll range of the low rows. Panels below the view could not be reached until the window or the list changed its size. The defect came with the thumbnails (`16bab0a`), not with the acceleration.
- **Changed:** The panel table updates its geometry when the row height changes. New test `test_panel_list_scrolls_after_thumbnails_make_the_rows_taller`, which failed before the change.
- **Cause of the roles:** No defect. The project was saved on 2026-12-03 in *Simple* mode, with the role *Sky* set by hand on all 23 panels and without masks. Such panels keep no automatic mask. Six of its frames, added to a new project as NEF and as TIFF, all got *Sky + Ground* and an automatic mask.
- **Checked:** Table and status column tests (10 passed), ruff. The full suite was not run.
- **Open:** *Role > Automatic* works on one panel at a time, so changing 23 panels takes 23 steps. 0.5.0b8 does not have the scroll bar change; until the next beta, change the height of the window.
- **Next:** Owner: decide when to build the next beta.

### 2026-12-26 - Dark box in a close view of the layers

- **Reported by the owner (0.5.0b8, `tests4`, MER, *Composite*):** After zooming in and waiting, a dark rectangle covers the middle of the view.
- **Cause:** Beyond 55 % zoom the full-resolution detail is drawn over the GPU picture. For *Composition* and *Ground* this detail did not say that it is photo data, so the viewer left out the sRGB encoding and ignored *Preserve Tone*. The pixel values were right; exports are not affected. The *Sky* layer was right. The defect is older than the acceleration stages. The test added with `2b09ba5` compared pixel values only and missed it.
- **Changed:** The detail of a layer carries the photo flag of its overview. New test `test_detail_window_is_shown_in_the_colors_of_the_overview` compares the displayed colors for linear, photo and RAW panels in three views; without the change the photo and RAW cases fail.
- **Checked:** A copy of `tests4` in the real OpenGL window (RTX 4070). In MER the mean color under the detail was 161/112/88 and became 91/42/28; now it is 160/110/85. MER, CAR and ZEA, sky and ground, both tones: at most 4 of 255 apart. Affected tests: 204 passed, 5 skipped, 1 failed; ruff clean. The full suite was not run.
- **Unstable test:** `test_returning_to_a_revision_rejects_old_jobs_and_keeps_the_saved_checkpoint` failed once while seven test runs shared the PC, before any detail is drawn. It passed in all six repeats with the change. The cause is not known.
- **Next:** Build the next beta with both fixes when the owner agrees.

### 2026-12-26 - Picture without vignetting, and overlays over the GPU picture

- **Reported by the owner (0.5.0b8, `tests4`, MER, *Composite*):** Switching *Vignetting* off gives a broken picture. *Grid*, *Highlight Overlap* and *Horizon* do not work when zoomed out.
- **Cause of the broken picture:** Without the falloff in the fit, the sky gradients took it for a slope of the sky. On `tests4` they reached 1.9 sky levels at the panel corners (0.14 with *Vignetting* on), and about a quarter of the pixels became negative. The export uses the same fit and had the same defect.
- **Changed:** With *Vignetting* off and *Sky gradient* on, the gradients come from a fit that includes the falloff. The falloff is not corrected, and only the offsets are fitted to the uncorrected samples. Nothing changes with *Vignetting* on or without gradients. The saved step `tonal` has version 5, so every project fits the tone once more.
- **Cause of the overlays:** The GPU picture painted its overlays only with a crop, panel outlines or a full-resolution detail, so grid, horizon and guides appeared only after zooming in. The highlight colored the CPU picture and the detail, never the GPU picture. *Composition* did not pass on the level pose, so *Horizon* had nothing to draw. A picture cropped just above the horizon hid the line; on `tests4` it lies 94 pixels below the picture.
- **Changed:** All overlays are painted over the GPU picture. *Ground*, and *Composition* without a GPU, now also have a grid and a horizon; before, the menu entries did nothing there. The highlight also works with *Preserve Tone*. The horizon shows beside a cropped picture, as far as the uncropped grid reaches. The menu entry *Horizon* is disabled when there is no level pose.
- **Checked:** A copy of `tests4` in the real OpenGL window (RTX 4070), whole mosaic in view: each of the three overlays changes the picture. With *Vignetting* off the gradients stay within about 0.14 and no pixel is negative. New tests cover the fit, the horizon, the highlight in both tones and each overlay over the GPU picture; they failed before the change. The full suite ran for 0.5.0b9 (next entry).
- **Known limit:** With *Vignetting* off the falloff of each panel stays visible, with steps of up to 17 % at the seams of `tests4`. That is what the switch asks for.
- **Next:** Local beta 0.5.0b9 (next entry).

### 2026-12-26 - Local beta 0.5.0b9

- **Built:** `dist/AstroMosaic-0.5.0b9-windows-x64/AstroMosaic.exe` (SHA-256 `4C1348B63DFB89A7FF6E76873995E88B279667D9711CC6EE89B0CC89B14CC8B7`) and `dist/astromosaic-cli-0.5.0b9-windows-x64/astromosaic-cli.exe` (`AEA4DA5B4BB7661A6B500743CE799F97DD94CC09057E0D9E149D764E353F5C61`) from a clean worktree at `0dd5e751a7e8ab26342fbd3efc4ffa59ebd817b8`, each with `BUILD-INFO.json`. [Release notes](docs/releases/0.5.0b9.md)
- **Checked (source):** The full suite in six parallel parts: 1547 passed, 15 skipped, 1 failed. `test_star_lists_round_trip_and_turn_into_a_control_frame` failed because `tools` is not importable when no other test of the same run has added the project folder to the import path; with `python -m pytest` its file passes. The real 16-panel composition test passed on its own (263 s) before the last change, the grid and horizon in *Ground*. Ruff clean.
- **Checked (package):** CLI check; desktop check on CPU and OpenGL (RTX 4070). A probe with the packaged runtime opened copies of `tests4` and `panaroma1` in the real window: *Grid*, *Horizon* and *Highlight Overlap* change the whole *Composition*, *Grid* and *Horizon* also *Ground*; the color of a close view stays within 1 of 255 when the detail arrives (*Composition*); with *Vignetting* off the levels equal those of the source; the list of 23 panels has its scroll bar. The real EXE shows its version in the title and closes with exit code 0.
- **Not checked:** A clean machine and other graphics cards. The close view of *Ground* in this probe showed only empty background. The real EXE was not operated by hand with a project.
- **Removed (owner decision):** 0.5.0b4, b5 and b6 with their release folders. `dist/` holds b7, b8 and b9. b5 and b6 stay on GitHub; b4 was never published and can be built again from `f00240b2d56685b7552faa77d98c3bdadada1e17`.
- **Next:** Owner: try 0.5.0b9.

### 2026-12-26 - Acceleration, rest of stages 2 and 4 (Q-081, Q-082, Q-083)

- **Asked by the owner:** complete the skipped parts of stage 2 and do stage 4. [Design](docs/superpowers/specs/2026-12-26-acceleration-b-complete-design.md). Branch `acceleration-b-complete`, merged into the local `main` as `a76c39f` on 2026-12-26 at the owner's word and deleted.
- **Export on the CPU:** Refined masks and gap fill are kept once per panel, and a tile is sampled and blended in parts that fit the CPU cache. `panaroma1` (273 megapixels) takes 83 s instead of 246 s. These steps left the export bit-identical (24 areas, 70 million values).
- **Close views:** Native pixels on the GPU without a CPU patch. Without a GPU, native tiles stay in memory; a stretch does not read them again.
- **Defect found, also in 0.5.0b9 and earlier:** An export fitted the ground tone on single pixels and the preview on averaged ones. The ground of an export differed from its preview by up to about 15 % in red on `panaroma1`. Both are the same now (`40b017d`), so exports of *Sky + Ground* projects change. The owner was told on 2026-12-26 and asked for the beta with this fix.
- **Defect found in the viewer:** Close views left the first half raster pixel at the top and left edge of the picture empty, up to 8 output pixels. Fixed in the shader.
- **GPU export:** The viewer's compositor draws large *Composition* and *Ground* photos after a check against the CPU, and the CPU continues after a failure. Off by default. 35 s instead of 83 s, and 46 s instead of 113 s with the default stretch; in the real window with the viewer open 38 s, and 99 % of the event loop pauses stay below 45 ms (longest 404 ms). [ADR-0051](docs/adr/0051-optional-gpu-export.md) supersedes ADR-0050.
- **Checked:** Pan, zoom and stretch in 126 cases on `panaroma1` and `s4_sg`, with and without a GPU, P95 at most 30.9 ms (measured before the shader change; the 36 cases of `panaroma1` with the GPU were repeated on the final code, slowest 27.0 ms). Every pixel of a GPU and a CPU export compared on both projects, on `panaroma1` also with two stretches: no shift on average, but 0.95 % of the pixels differ by more than one 8-bit step with the default stretch. The full suite in seven parallel parts: 1625 passed, 16 skipped. After it came the reset check, the check after the stretch and a tooltip; the tests of the export, the viewer, the command line and the setting passed again. The OpenGL tests on their own. Ruff and mypy (`src`) clean.
- **Not checked:** AMD and Intel graphics, a PC with little video memory, a packaged build.
- **Known limit:** Without a GPU the *Composition* overview is only as wide as the preview scale sets it (704 pixels at 50 % on `panaroma1`), because refinement covers only *Sky*. This is the same in `main`.
- **After the merge:** The merged code equals the tested branch. 43 export tests and 73 OpenGL tests passed again, ruff and mypy clean.
- **Next:** Local beta 0.5.0b10 (next entry), and the owner's decision on Q-083.

### 2026-12-26 - Local beta 0.5.0b10

- **Built:** `dist/AstroMosaic-0.5.0b10-windows-x64/AstroMosaic.exe` (SHA-256 `D22201DA2EC784553AB485756375944F8C183A3B31EEE9662C68D14530CE64C3`) and `dist/astromosaic-cli-0.5.0b10-windows-x64/astromosaic-cli.exe` (`5889DC01E429F0A4C947057BEC7012E8C9BD858F942687E4317E6578A66DA9EA`) from a clean worktree at `568dadaa677c54f66ce78280117bb08d638a1421`, each with `BUILD-INFO.json`. [Release notes](docs/releases/0.5.0b10.md)
- **Checked (source):** The code is that of the merge `a76c39f`; only the version and documents changed since. Its tests are in the previous entry.
- **Checked (package):** CLI check; desktop check on CPU and OpenGL (RTX 4070). The real EXE shows its version in the title and closes with exit code 0. A probe with the packaged runtime drove the real window on copies of `s4_sg` and `panaroma1`:
  - The *Composition* and *Ground* exports of `s4_sg` equal those of the source build in every value.
  - The exported ground of `s4_sg` has the brightness of its preview: 0.01 % apart in total, at most 0.6 % in vertical strips of the picture.
  - Close views of `s4_sg` on the GPU use native pixels from 4:1. At 1:1 a reduced level is enough, because the output is smaller than the panels.
  - `panaroma1` was exported on the GPU and on the CPU. The two files differ exactly as measured from source with the default stretch (0.95 % of the pixels by more than one 8-bit step).
- **Speed with a busy graphics card:** A game used the GPU during all checks. The GPU export of `panaroma1` then took 240 s and the CPU export 226 s, so the GPU brought no gain. The video memory limit was 20 % for this run. The speed of the package on a free PC was not measured.
- **Not checked:** A clean machine, other graphics cards, and the real EXE operated by hand with a project.
- **Removed:** 0.5.0b7 from `dist/`; b8, b9 and b10 stay. The build worktree, its environment and the probe.
- **Next:** Owner: try 0.5.0b10, export *Sky + Ground* projects again where the ground tone matters, and decide on Q-083.

### 2026-12-27 - Photo export formats

- **Asked by the owner:** FITS, JPEG and PNG export, with a selectable bit depth, JPEG quality and alpha channel, and a FITS file with all the data it can hold. [Design](docs/superpowers/specs/2026-12-27-photo-export-formats-design.md), [ADR-0052](docs/adr/0052-photo-export-formats.md). Branch `photo-export-formats`.
- **Done:** The export window and `project export-photo` offer TIFF (8, 16, 32), PNG (8, 16), JPEG (quality 1-100) and FITS (16, 32). The window remembers the last choices. Scientific exports also write RGB FITS. The guided `mosaic <project>` refuses an unsupported suffix before the solve.
- **Output limit:** Photos in every encoding may cover the grids that the default TIFF may cover. `panaroma1` at full size (273 megapixels) is above the default 2 GiB limit for TIFF and FITS, as TIFF was before.
- **Checked on real data:** On `panaroma1` (limit raised to 4 GiB) and `s4_sg` the picture and the coverage in the FITS file equal the TIFF in every pixel. `panaroma1` took 173 s and 6.6 GB as FITS and 140 s and 2.2 GB as TIFF, both running at the same time. PNG equals TIFF; JPEG at quality 95 is 1.2 of 255 codes off on average (`s4_sg`). PNG encoding takes 3.5 s for 96 megapixels, JPEG 0.5 s.
- **PNG and JPEG at full size:** `panaroma1` with the default limit takes 227 s and 1.5 GB as PNG and 209 s and 181 MB as JPEG, both running at the same time. Both decode at 16294 x 16766.
- **Found in the last check:** The export window closed TIFF by the size of the default encoding, although 8 bits or no alpha fit. It now follows the chosen options. The Windows build script did not bundle the JPEG codec, so JPEG would have failed in an EXE; it does now, and the package check writes all four formats. That check passed against the source program only.
- **Checked by tests:** The samples and metadata of the default TIFF are unchanged (hashes before and after on a synthetic project). The full suite ran in seven parallel parts: 1671 passed, 20 skipped, and two tests failed because they expected RGB FITS to be refused. They now check the new behavior and pass. The nine OpenGL export tests, ruff and `mypy src` pass. The agy review approved without findings.
- **Not checked:** Opening the files in PixInsight, Siril or Photoshop, the window operated by hand, and a packaged build.
- **After the suite:** The export window, the size rule and the packaging changed. The export window tests, the related desktop tests, ruff and `mypy src` passed again; the full suite was not repeated. The agy review was made before these changes.
- **Merged (2026-12-27):** Into the local `main` as `44a21bf` at the owner's word, without conflicts; the merged code equals the branch. The owner stopped the repeated full suite, so it did not run on the final code.
- **Next:** Owner: decide on a beta and on the output limit ([Q-084](questions_open_topics.md#q-084---output-limit-of-very-large-photo-exports)).

### 2026-12-27 - Large CPU exports in four processes

- **Changed:** Owner request. A CPU export from 24 megapixels runs in four processes that share the logical processors of the performance cores (4 x 3 threads on the i5-14600K). With fewer than three threads for each, by processor or working budget, one process renders as before. When the processes cannot start or one is lost, one process goes on from the next tile. [ADR-0053](docs/adr/0053-export-in-processes.md)
- **Checked (source):** The complete export of `panaroma1` is the same file, byte for byte, in one process (79.1 s) and in four (69.4 s), one run each. New tests cover the shares, equal pixels, order, tile errors, cancellation, a lost process, little memory and reopened FITS, TIFF and XISF files. The affected tests passed (437 passed, 9 skipped); the full suite was not run. Ruff passes and mypy has no error in the changed files.
- **Found:** Twelve threads are little faster than four, and about a third of the processor time is spent in the Windows kernel. The likely cause is large temporary arrays allocated for every tile; this was not examined.
- **Not checked:** The packaged EXE, other processors, and a RAW set without a developed copy.
- **Next:** Owner: merge or not. Then measure reused temporary arrays. The branch `photo-export-formats` of another session also changes `pipeline/mosaic.py`.

### 2026-12-27 - Exports on the performance cores with less new memory

- **Changed:** Owner request, on the same branch. The processes use tiles of 240 pixels and blend 16384 pixels at a time, so that most arrays stay below the size from which Windows maps new memory for each. The threads of an export in one process, and the thread that writes the file, prefer the performance cores while it runs. [ADR-0053](docs/adr/0053-export-in-processes.md)
- **Found:** Windows runs an export in one process mostly on the efficiency cores when it is started in the background. On part of the picture the old code then reached 1.6 to 1.7 megapixels/s instead of 3.5, so the 79 s of the entry above were a good case. Complete exports of 116 to 180 s were measured with an intermediate version.
- **Checked (source):** Complete exports of `panaroma1` take 62, 63, 69 and 73 s with four processes and 86 s with one (before its block size went back to the old one). Every file is byte for byte the one from before. Cancelling a real export took 0.2 s and left no process and no file. `main` with the photo export formats is merged into the branch; TIFF, PNG, JPEG and FITS photos are the same from four processes and from one (new tests). The affected tests passed on the merged code (565 passed, 9 skipped); the full suite was not run. After the last change of the block size only the export, parallel and composition tests and one real export ran again. Ruff passes and mypy has no error in the changed files.
- **Not checked:** The packaged EXE, an export from the desktop window, and other processors.
- **Next:** Owner: merge or not.

### 2026-12-27 - Setting for the partitioned CPU export

- **Changed:** Owner request. *Settings → Partitioned CPU Export* turns the four processes on; it is off by default and remembered. Exports from the CLI always use one process. The choice of performance cores stays on for every export. [ADR-0053](docs/adr/0053-export-in-processes.md)
- **Checked:** The affected tests passed on the final code before the merge, at the owner's word (552 passed, 10 skipped); the full suite was not run. Ruff passes and mypy has no error in the changed files. The agy review of the branch (reading only) asked for changes and approved the fixes. Fixed: an error while writing now ends the processes before it leaves the export, a panel with `CROTA` keeps the export in one process, start failures close their pipes, memory is checked before the panels are shared, and the tests now notice a silent fallback. Left: an enhanced RAW panel without a decode cache is developed once although the export does not need it.
- **Not checked:** The packaged EXE, and the setting used by hand in the desktop window. No export was timed after the setting and the review fixes.
- **Next:** Owner: decide on a beta.

### 2026-12-27 - Panorama temperature and tint, design draft (Q-085)

- **Changed** Drafted the [design](docs/superpowers/specs/2026-12-27-panorama-color-design.md) of one temperature and tint setting for the whole panorama. The owner ruled out manual color per panel. No code.
- **Verified** Small calculations only: the color and the stretch combine into one curve per channel within 6e-15, and the slider range is about one stop between red and blue. No test ran and no real picture was colored.
- **Next** The owner approves or changes the design; then the lead writes the implementation plan.

### 2026-12-27 - Automatic color calibration added to the design (Q-085)

- **Changed** Extended the [design](docs/superpowers/specs/2026-12-27-panorama-color-design.md) with *Auto color*: one set of gains for the panorama from Gaia star colors, at the owner's request. No product code.
- **Measured** With a throwaway read-only script: `panaroma1` is 1.73 stops too red from 9967 stars in 2.5 s, `pano16-denoise` 0.79 stops from 6093 stars in 0.7 s. On the same stars in eight `panaroma1` frames the raw sensor values agree within about 0.1 stop. A method without the catalog was up to 0.3 stop off.
- **Open** Long lenses and long exposures, where the chosen stars may be saturated. Previews were judged by the lead only, and no application test ran.
- **Next** The owner approves or changes the design; then the lead writes the implementation plan.

### 2026-12-27 - Neutral shadows (Q-085)

- **Changed:** Owner request. A switch beside *Tone*, off by default, fades the color of areas far darker than the sky to gray in the preview and in photo exports, in both tones; the CLI option is `--neutral-shadows`. It is a view setting like *Stretch* and is not saved in the project. Linear FITS pixels and scientific exports do not change. Commit `755ad51` on the branch `neutral-shadows`, not merged. [Rule and limits](docs/superpowers/specs/2026-12-27-panorama-color-design.md#neutral-shadows-implemented-apart-from-the-rest)
- **Measured:** On `panaroma1` the darkest 7% go from 76/16/36 to 40/40/40 of 255 in the preview and to 42/31/34 in the full export scaled down; the brightest 80% keep their color. Both real sets were exported at full size on the GPU (45 s and 21 s). The switch takes about 0.07 s.
- **Checked:** The affected tests passed on the final code (370 passed, 4 skipped, with the OpenGL tests on a native desktop). Ruff passes and mypy has no new error.
- **Not checked:** The full suite, the packaged EXE, and the switch used by hand in the desktop window.
- **Next:** Owner: judge the look, and merge or not.

### 2026-12-27 - Auto color, temperature and tint (Q-085)

- **Changed:** The owner approved the [design](docs/superpowers/specs/2026-12-27-panorama-color-design.md). *Auto color* sets three gains for the whole photo from the Gaia colors of its stars; *Temperature* and *Tint* act on top. All three are in *Light & Color*, in `project set-photo` and in the project (manifest version 23, written only when used). A slider starts no job and is one undo step. Linear FITS cubes and scientific exports do not change. Branch `panorama-color`, which contains `neutral-shadows`; not merged. [ADR-0054](docs/adr/0054-panorama-color.md)
- **Measured:** `panaroma1` is 1.74 stops too red and 0.16 too weak in blue (12,170 stars, 0.3 s), `pano16-denoise` 0.88 and 0.04 (6,258 stars, 0.1 s). A later preview reuses the result. The red value of 0.79 for `pano16-denoise` in the draft came from a biased cut in the script.
- **Checked:** With the default settings, exports of both real sets on a grid of 1600 pixels are byte-identical to `main` in both tones. Both sets were exported at full size on the GPU with *Auto color* and a temperature of 50 (45 s and 21 s). The window was run on `pano16-denoise` with *Auto color* and a slider change. In windows of 512 x 512 pixels at full size (sky, ground and a bright part of both sets) the median difference between export and preview is 0 in every channel. All OpenGL tests passed on the native desktop with the changed shaders, except two that need the M17 reference data. The full suite, without OpenGL, in four parts: 1703 passed, 47 skipped and 11 failed. Ten of these were stand-ins in the CLI flow tests that returned no result; they pass after the fix.
- **Test fixed:** The eleventh, `test_returning_to_a_revision_...`, failed in 8 of 15 runs on the branch and also in 2 of 15 on `main`. It pressed undo before the first picture was shown. With a wait for the picture it passed 15 of 15 runs.
- **Not checked:** The packaged EXE, long lenses, and a panorama of mixed cameras.
- **Next:** Owner: judge the look and the slider range, and merge or not.

### 2026-12-27 - Plan for star colors between panels (Q-085)

- **Changed:** Wrote a [draft plan](docs/superpowers/specs/2026-12-27-star-color-matching-design.md) for an optional correction per panel, at the owner's request. No product code.
- **Measured:** With throwaway scripts, on stars the fit did not see: red and blue gains from stars that two panels share lower the star color step from 0.17/0.16 to 0.11/0.06 stop on `pano16-denoise` and from 0.12/0.12 to 0.11/0.09 on `panaroma1`. Matching each panel to the catalog made `panaroma1` worse.
- **Not checked:** The ground, exports, and a set of mixed cameras.
- **Next:** Owner: approve or change the plan.

### 2026-12-27 - Projection report (Q-086, Q-087)

- **Changed:** Wrote the [sky projection report](docs/projection-report.md) at the owner's request, and opened Q-086 and Q-087. No product code.
- **Measured:** With throwaway read-only scripts on the saved alignments, full frames without sky masks: Auto Frame gives 687 (`pano16`) and 4,042 (`panaroma1`) megapixels in Panini, and 1,155 in Mercator for `panaroma1`. With a stretch limit of 3 these become 203, 335 and 425.
- **Sample frames:** Rendered both sets with the limits 2, 3, 4 and 6 drawn in (`output/projection_limits/`, local). They support 3. The owner's idea of a frame in the preview is in [Section 4.7](docs/projection-report.md#47-show-the-frame-limit-in-the-preview).
- **Not checked:** No real export was compared for damage from shrinking.
- **Next:** Owner: decide on the order and the stretch limit ([decisions](docs/projection-report.md#6-owner-decisions)).

### 2026-12-27 - Star colors per panel rejected, Auto color corrected (Q-085)

- **Decided:** No correction per panel. The owner left the decision to the lead session, and the first check of the [plan](docs/superpowers/specs/2026-12-27-star-color-matching-design.md#why-it-was-rejected) failed: outside the overlaps the star colors of both sets spread more with it. In broad light the TIFFs of `pano16-denoise` agree with their camera files within 0.05 stop in every panel.
- **Changed:** *Auto color* uses stars of magnitude 6.5 to 7.5 instead of 4.5 to 7.5. The denoised TIFFs show bright stars in another color. Stored results are measured again (step version 2).
- **Measured:** `pano16-denoise` red +0.77 instead of +0.88, against +0.74 in the camera files; `panaroma1` +1.75 instead of +1.74.
- **Checked:** Previews of both real sets, the 27 color tests (two OpenGL tests skipped), Ruff and mypy (32 known errors). Not repeated: full suite and exports, because only the choice of stars changed.
- **Next:** Owner: decide on the merge of `panorama-color`.

### 2026-12-27 - Stretch limit of Auto Frame and the export frame (branch `frame-limit`)

- `RenderSpec.stretch_limit` (default 3, owner's choice) crops Mercator and Panini grids where the sky is stretched more than this. The grid still holds the whole footprint, so the crop editor can bring the rest back. It is in Mosaic Settings (*Largest stretch*), in the CLI (`--stretch-limit`) and in the manifest: version 24, written only for a value other than 3. Version 23 belongs to the unmerged branch `panorama-color`; this branch refuses it, so the merge of both must accept 23 and 24.
- The preview draws a dashed *Export Frame* with the size in megapixels (Overlays menu, on by default). Exports do not contain it. The area outside is visible in the crop editor, not in the normal preview.
- Fixed on relative (unanchored) alignments: the crop editor showed only the cropped picture, and *Apply Crop* was ignored because the grid was fitted again without the crop lock.
- Measured with full frames: `panaroma1` MER 1155 to 442 MP, Panini 4042 to 360 MP; `pano16` Panini 687 to 219 MP, MER unchanged at 154 MP. ZEA, STG, CAR and CEA do not depend on the limit.
- Checked: preview, crop editor, Apply Crop and photo export agree in size in the offscreen window on `pano16_denoise` (Panini) and `panaroma1` (MER) at 240 arcsec/px; affected tests, ruff; mypy has no error in the changed files. Not run: the full suite, a native-size export, the GPU preview with these grids.
- `test_returning_to_a_revision_rejects_old_jobs_and_keeps_the_saved_checkpoint` fails now and then, on `main` too (1 of 8 runs; 4 of 8 here). The one-line wait on `panorama-color` fixes it (10 of 10).
- Next: merge after or with `panorama-color`; then update Q-086 and `docs/projection-report.md`, which are still uncommitted in the main checkout.

### 2026-12-27 - Color defaults and the merge of both branches (Q-085, Q-086)

- **Decided:** The owner asked to turn on what is good to have on, and to merge both open branches. On both real sets *Auto color* and *Neutral shadows* together gave the best picture. *Temperature* and *Tint* are a matter of taste and stay at 0.
- **Changed:** New projects (window and `project create`) start with *Auto color*. A saved project keeps its own setting. *Neutral shadows* belongs to the view, so it is on for every photo; photo exports of the CLI follow, with `--no-neutral-shadows` to turn it off. New projects need manifest version 23, so 0.5.0b10 and older cannot open them.
- **Merged:** `panorama-color` and `frame-limit`. The reader accepts versions 23 and 24, and a project with both settings gets 24.
- **Fixed:** The level of the neutral shadows is rounded to six digits. The previews of the window and of the CLI differed in the last bit, which gave the same picture with another header value.
- **Checked:** Full suite in four parts on the merged code: 1729 passed, 47 skipped, 1 failed. The failure showed that the CLI must follow the window; after that change all tests of the CLI, the desktop project and the photo tone passed. The OpenGL tests ran natively and pass; five needed the new default. Photo exports of `pano16-denoise` (Panini) and `panaroma1` (Mercator) at 300 arcsec/px with a stretch limit of 2.5, *Auto color* and *Neutral shadows*. Ruff passes, mypy has its 32 known errors.
- **Not checked:** The packaged EXE, a native-size export and long lenses.
- **Next:** Owner: decide on a beta, and judge the colors and the frames in it.

### 2026-12-27 - Straighten, perspective shift and `set-view` (R4c, branch `r4c-composition`)

- Branch `r4c-composition` starts from `frame-limit` (`c827296`), because both change the same files. Merge `frame-limit` first.
- New: the *Straighten* tool, *Shift (px)* in Mosaic Settings, and `project set-view --yaw --pitch --roll --shift-x --shift-y --reset`. Manifest version 25 is written only for a shift or saved lines.
- Fixed: on a relative alignment with Auto Frame off, a typed view in Mosaic Settings was dropped, because the center was not locked.
- Checked: synthetic pitch and roll of 3 degrees recovered within 0.05 degrees in all seven projections, with two verticals and with a mixed pair; an integer shift equals a moved crop; the FITS WCS of a shifted TAN export agrees with the grid within 0.05 px. On `pano16_denoise`, a line drawn with the mouse on the trunk in the offscreen window became upright within 0.001 degrees in ZEA (from 21.8) and MER (from 3.6); the preview and the photo export of a shifted grid use the same grid and size. Placement and shift survive save and reopen on both sets. 503 affected tests, ruff, and mypy on `src` pass.
- Limit: the trunk on `pano16` leans in nature. As the only line in MER it moved the view from pitch 2, roll 3 to pitch 5.6, roll 3.4, away from the level pose. *Level* in Mosaic Settings is the better choice for such a set.
- Not done: an independent review (the agy reviewer returned no report twice), drag handles for the shift on the rulers, the full suite, the GPU window, a packaged build and the owner's check, so R4c is not complete.
- Next: merge after `frame-limit` and `panorama-color`; the manifest reader must then accept 23, 24 and 25.
- **Merged into `main` (2026-12-27):** With `panorama-color` and `frame-limit` in it; the reader accepts versions 23 to 25. Full suite in six parts: 1750 passed, 47 skipped, 1 failed. The failure was the command name: `set-placement` was the name of a retired 2D command, so the new command is `project set-view`. The affected tests pass after the change. The owner tries it with the next changes; no beta was built.

### 2026-12-27 - Size and smooth downsizing of photo exports (Q-087)

- **Requested:** The owner asked for step 4.3 of the projection report, with the choice in the export window, and without the agy coder.
- **Added:** *Size* (5 to 100%) and *Smooth downsizing* in the photo export window, `--size` and `--smooth` in `project export-photo`. The filter averages N x N samples in each output pixel ([ADR-0055](docs/adr/0055-smooth-downsizing.md)). Both start at the present behavior; the window remembers the filter and not the size. A format that is too large for the full grid becomes available at a smaller size.
- **Checked:** On `pano16-denoise` the flux of 437 stars spreads by 14.4% at half the size and by 2.3% with the filter; at a quarter by 34.5% and 3.0%. New tests: the output equals the mean of a finer raster, also in the layer codes and the ground weight; one and four processes write the same file; without shrinking the file is the same byte for byte; a small memory budget; WCS of the smaller grid; the horizon keeps its place in a strong reduction. A *Sky + Ground* export of `pano16-denoise` at 50% looks right, with less grain and no single bright pixels. An export at 50% through the real window (offscreen) gave the shown size.
- **Found and fixed while checking:** The panels were matched on the reduced grid, which changed the brightness offsets of plate-solved photos. They are matched on the full grid now. The averaged levels first moved the horizon by a third of an output pixel; masked panels take a finer level now.
- **Time:** `panaroma1` at 25% took 168 s with native pixels and takes 21 s with the averaged levels.
- **Merged into the local `main` (2026-12-27).** Not pushed and in no beta.
- **Suite:** The full suite in six parts: 1768 passed, 47 skipped, none failed. Ruff, and mypy on `src`, pass.
- **Not checked:** A visible window on the second monitor, the stars of `panaroma1` and a packaged build.
- **Next:** Owner: try it with the next changes. Then step 4 of the report, the fit after a projection change.

### 2026-12-27 - Fit a fixed grid after a projection change (branch `fit-grid`)

- **Requested:** Step 4.4 of the [projection report](docs/projection-report.md#44-fit-the-grid-after-a-projection-change).
- **Added:** After a projection change with *Auto Frame* off, the *Projection* section offers *Fit Size* when a part of the picture is outside the grid. The rules are in `shown_sky` and `refit_grid` (`pipeline/framing.py`); `RefitOffers` (`ui/preview_state.py`) decides when to compare. The manifest does not change.
- **Decision:** The offer compares with the covered pixels of the last picture and not with the panel frames, which the preview worker would have to open again. So it respects masks, the ground layer and a grid that shows only a part. It needs a finished preview, and takes 46 to 83 ms with the change itself.
- **Found while checking:** An alignment without a place on the sky fits its grid in every preview, also with *Auto Frame* off. The first version claimed a loss there. It makes no offer for such projects now, unless they have a shift, which keeps the size. A fit to the *Sky* layer alone left out 2 to 7% of the *Sky + Ground* picture, so only *Composition* counts in such projects. A new Align ends an offer.
- **Checked:** On anchored projects of both sets in the real window (offscreen, CPU): `pano16-denoise` as *Sky + Ground* to STG (26% outside) and Panini (17%), `panaroma1` to STG (53%). After the click the lost parts are back, the view is the same and no second offer appears. A photo export of a fitted `pano16-denoise` grid (STG, 10% size) covers the same part as its preview. New tests: all four wide projections, no offer without a loss, crop and shift, the stretch limit, TAN beyond 90 degrees, a chain of changes, undo and redo, and the cases without an offer.
- **Suite:** The full suite in six parts at `3777e0e`: 1802 passed, 47 skipped, none failed. After the last corrections the 49 affected test files: 511 passed, 18 skipped. Ruff, and mypy on `src`, pass.
- **Not checked:** A visible window on the second monitor, the GPU window, a full-size export of a fitted grid and a packaged build.
- **Merged into the local `main` (2026-12-27).** Not pushed and in no beta.
- **Next:** Owner: try it with the other changes. Then step 5 of the report, plain names and a recommendation.

### 2026-12-27 - Plain projection names and a suggestion (branch `projection-names`)

- **Requested:** Step 4.6 of the [projection report](docs/projection-report.md#46-make-the-choice-easier).
- **Added:** Plain names on the projection cards, a line with the size of the sky and the suggested projection, a dot on its card, and warnings for Panini and TAN. `measure_field` and `recommend_projection` (`pipeline/framing.py`) hold the rules; every preview returns the measured field beside its level pose. The manifest and the CLI do not change.
- **Removed:** The list below the cards, which chose the same thing. The chosen card again changes nothing, so it keeps the crop.
- **Decision:** The suggestion never changes the projection. The first Align still changes the default TAN to Mercator for a level row.
- **Checked:** Real alignments: `pano16` 234 x 62 degrees gives Mercator, `panaroma1` 360 x 96 degrees with the zenith gives ZEA. Real window, offscreen with the CPU: *Sky + Ground* of `pano16-denoise` and the sky of `panaroma1`. New tests for a row, a full turn, the zenith, a vertical row, a narrow field, the Panini width and the panel texts.
- **Suite:** The full suite in six parts: 1810 passed, 47 skipped, none failed. Ruff, and mypy on `src`, pass.
- **Not checked:** A visible window on the second monitor and a packaged build. The names are the lead's proposal.
- **Next:** Owner: judge the names, and try steps 4.2 to 4.6 together. The classic cylindrical projection and the optional items wait for the owner's decision.

### 2026-12-27 - H-alpha design checked on a real set (Q-079, Q-088)

- **Changed:** Revised the H-alpha part of the [panorama reference design](docs/superpowers/specs/2026-12-25-panorama-reference-design.md) on branch `halpha-blend`, at the owner's request, and brought its findings up to date with the export formats, the panorama color and the preview process. Opened Q-088. No product code.
- **Measured:** With throwaway scripts on the owner's Bolu set (two color and two H-alpha stacks, 50 mm): all four frames align in one ordinary project, once the landscape frame is turned by 90°. Taking each frame's own green and the color picture's red off its red leaves less noise, lens falloff and star light than the first formula. The bulge still turns slightly pink. A mask on the stars cuts holes into the nebulae. [Result](docs/superpowers/specs/2026-12-25-panorama-reference-design.md#62-h-alpha-trial-2026-12-27)
- **Proposed:** The H-alpha blend comes first in ordinary mosaic projects (R11.2a), before the finished panorama.
- **Checked:** Links and headings of the changed documents. No application tests, because no code changed.
- **Not checked:** The Photoshop panorama of the set, full resolution, *Sky + Ground*, held-out stars, and a second set. The pictures were judged by the lead session only.
- **Next:** Owner: judge the comparison pictures (`.tooling/wt-halpha/output/halpha/`, local) and decide on the order. Lead: then the ADR and the plan.

### 2026-12-27 - Plan for the H-alpha blend (Q-079, Q-088, Q-089)

- **Decided:** The owner approved the H-alpha blend in ordinary mosaic projects (R11.2a) as the next stage.
- **Changed:** Wrote [ADR-0056](docs/adr/0056-halpha-layer.md) and the [implementation plan](docs/superpowers/plans/2026-12-27-halpha-blend.md) with nine tasks, on branch `halpha-blend`. The design now says what happens to the stars. Opened Q-089. No product code.
- **Measured:** With throwaway scripts at full resolution on two fields of the Bolu set. A star step that acts only where the color picture has a star halves the scatter of the star light in frame 1 and keeps almost all nebula light. A RAW frame through the same filter, supplied by the owner, linked with the H-alpha stack at 0.14 px median and works with the same formula. The filter is a duoband for H-alpha and O III, so taking the frame's own green off costs up to a quarter of the nebula red. The fit gives other numbers on a crop, so it has to use the whole frame. [Result](docs/superpowers/specs/2026-12-25-panorama-reference-design.md#62-h-alpha-trial-2026-12-27)
- **Checked:** Links and headings of the changed documents. No application tests, because no code changed.
- **Not checked:** Mono H-alpha, a target rich in O III, *Sky + Ground*, held-out stars and a second set.
- **Approved (2026-12-27):** The owner approved the plan and chose the camera RAW H-alpha frame `SHZ_3630.NEF` as the reference for gates and tuning; the stacks are the second case. `main` with the photo downsizing was merged into the branch first.
- **Next:** Lead: Task 1, turned frames.
- **Starless frames (Q-090):** The owner asked about removing stars from the H-alpha frame with StarNet2 first. Recorded as a later option. Its license forbids using its output to develop or test other software, so no comparison was made. The MIT-licensed network of Starrem2k13 was tried instead: better on bright stars, not on normal ones, and it takes 35-74% of the added H-alpha layer at M20 and M17 (less in the frame itself). The planned star step stays.

### 2026-12-27 - Landscape and portrait frames of one lens (Q-088)

- **Changed:** Task 1 of the [H-alpha plan](docs/superpowers/plans/2026-12-27-halpha-blend.md), on branch `halpha-blend`. Frames in the minority orientation of a lens group are turned after star detection, so links, adjustment and catalog matching see one image size. The other direction of the turn is tried when the lens center can be tested, and the smaller median residual wins. The solution saves the turns (format 4, manifest version 26, only when a panel is turned). Sidecars, crops, masks, control points, ground and rendering keep the pixels of the file. The Align report names a turned panel.
- **Measured on the Bolu set:** Before, `SHZ_3630.NEF` and `Halpha_50mm_p1.tif` stayed unplaced. Now the two color stacks and the RAW frame give three placed panels at 0.37 px median (0.88 with the other direction), after catalog matching 0.42 px; the four stacks give four placed panels at 0.58 px, after catalog matching 0.63 px. The catalog residual with the RAW frame is larger than for the color stacks alone (median 1.27 against 0.91 px, P95 4.6 against 2.9 px), mostly outside the frame center. The two passes of the catalog adjustment had not converged: with three passes it keeps 4,115 instead of 2,959 stars and P95 falls to 3.3 px. Opened Q-091 for this, because a change would touch every project. The report of `pano16` is identical apart from times.
- **Checked:** The detected stars of the real frames, in the pixels of the files, meet through the saved cameras within 0.36 to 1.0 px median for every pair that overlaps well. Rendered on one grid (3,000 px at 24 arcsec/px), 2,632 stars of the RAW frame lie within 2 output pixels of the color picture, 0.50 px median. New tests in `tests/numerical/test_turned_frames.py` (24). The independent review found no fault in the code and asked for tests of anchoring and `--save-stars` on a turned panel; both were added, and they fail when the lines they cover are broken. 152 tests of alignment, anchors, ground, RAW and composition pass, and 226 of project files, CLI, bands and exports (2 skipped).
- **Not checked:** The full suite (planned for Task 9), the desktop window, and ASTAP crops on a turned panel. The ground stitch still takes one image size.
- **Next:** Lead: Task 2, marking panels as H-alpha. Q-091 before anything is tuned on the RAW frame (Task 4).

### 2026-12-27 - Panels marked as H-alpha

- **Changed:** Task 2 of the [H-alpha plan](docs/superpowers/plans/2026-12-27-halpha-blend.md). A panel can be marked as H-alpha (`ProjectPanel.halpha`). Align and plate solving still use it; the color picture, the ground layer, the bands and the automatic frame do not. The project keeps *Strength*, *Noise threshold* and *Star light* (`HalphaSettings`), and a manifest of version 26 stores them only when needed. `suggests_halpha` reads the mark from file and filter names. Nothing in the window or the CLI sets the mark yet, and nothing is blended.
- **Behavior:** Marking puts the panel into the sky, and giving it a ground role removes the mark. An export stops when an H-alpha file is missing or changed. A project with only marked panels asks for a color panel.
- **Checked:** An export with a marked panel is identical, in pixels and tone levels, to the same project rendered for its color band. New tests in `tests/integration/test_halpha_project.py`; 165 tests of projects, bands, ground, placement and Align in the window pass. The independent review found two weak tests, which were made stricter.
- **Next:** Lead: Q-091, then the numbers of the blend (Task 3).

### 2026-12-27 - More passes of the catalog adjustment where it had not converged (Q-091)

- **Changed:** The catalog adjustment of Align still matches and adjusts twice, and now goes on, up to four times, while a panel matches with the widest final radius (6 px). That radius means that the projection is still off by several pixels and that stars are missing.
- **Measured:** Color stacks with `SHZ_3630.NEF`: three passes, 4,115 instead of 2,959 stars, 1.06 px median (was 1.27) and 3.28 px P95 (was 4.57). A trace of the passes showed that panel positions still move by up to 3.2 px in the third pass and 1.0 px in a fourth, which the rule does not run. The reports of `pano16` and of the four Bolu stacks are identical apart from times. `panaroma1` converges in two passes: its largest radius is 3.0 px and a third pass moves nothing.
- **Cost:** The extra pass runs only on such sets. Aligning the reference set takes about 60 s.
- **Checked:** A new test in `tests/numerical/test_catalog_match.py`; 62 tests of catalog matching, anchors, placement and turned frames pass.
- **Next:** Lead: the numbers of the blend (Task 3). The blend is tuned on this alignment.

### 2026-12-27: The numbers of the H-alpha blend (Task 3 of R11.2a)

- **New:** `photometry/halpha.py` with the fit of the other light, the brightness ratio of two frames, the star step, the smoothing, the gain and the formula that adds the light to red. It has no caller yet, so projects do not change.
- **Changed against the trial:** the clipping of the fit follows the median of the sky. Without that a bright nebula shifted the first fit and normal sky was thrown out: green came out as 0.82 instead of 0.90 in the test.
- **Independent review:** five findings, all confirmed and fixed. Red could pass the white level by one rounding step, the star step read masked pixels as zero sky at the corners of a mask, places outside the frame stopped the fit, a layer without gain could give missing pixels, and one test was too weak.
- **Checked:** 23 new tests, `ruff` and `mypy`. The star step takes about 0.5 s for a tile of 1,050 × 1,050 pixels.
- **Next:** Task 4, the layer as a tiled render.

### 2026-12-27: The H-alpha layer as a tiled render (Task 4 of R11.2a)

- **New:** `pipeline/halpha.py`. The marked panels are placed on the grid of the color picture, freed of the other light, matched with each other, freed of star light, smoothed and handed on beside each tile as light and weight. Nothing adds the layer to a picture yet. Panels that cannot be used are left out with a reason.
- **Behavior:** Only photo renders and visual previews prepare the layer. Green, blue and the ground keep their pixels. Where the edges of two H-alpha frames overlap, their fades add up to at most 1. The star step measures its scatter in windows at fixed places, without the horizon gap fill, and saves it. The fit uses a reduced frame whose size follows the memory limit.
- **Measured on the Bolu set:** With `SHZ_3630.NEF`: 1.376 times the green light and 0.139 times the red of the color picture are taken off, noise 0.0033, gain 10.9, prepared in 4.9 s. With the two H-alpha stacks: noise 0.0012, gain 20.4, prepared in 8.4 s.
- **Independent review:** Two rounds. The first found seven faults, all confirmed and fixed; the worst was a star step that ignored the memory limit of a tile and saved a wrong result. The second approved the code; its one small finding is fixed as well.
- **Checked:** 38 tests of the layer and 25 of its numbers, `ruff`, and 158 related tests of composition, downsizing, projects and exports (1 skipped, because the `pano16` set is not in the data folder).
- **Known:** The bright bulge of the Milky Way keeps a faint rest of light in the layer of the RAW frame.
- **Next:** Task 5, the blend in photo exports.

### 2026-12-27: H-alpha in photo exports (Task 5 of R11.2a)

- **New:** A photo export blends the H-alpha layer into red after the color gains and *Neutral shadows* and before the levels. A FITS photo keeps its linear picture free of it and stores light and weight in the extension `HALPHA`. The headers hold `HASTREN`, `HATHRESH` and `HAPANELS`.
- **Behavior:** Such an export runs on the CPU and gives the reason. The levels are measured without H-alpha. At strength 0 nothing of the layer is prepared.
- **Independent review:** Two findings about tests, both confirmed and fixed: the size estimate with the light had no test, and two type errors in the new tests. `mypy` had been run on `src` only; it now reports none in the files of this work, and 33 older ones in other tests.
- **Checked:** 14 tests of the export, 21 of the output size, and the photo format, photo correction, panorama color and export process tests.
- **Next:** Task 6, the blend in the preview.

### 2026-12-27: H-alpha in the preview (Task 6 of R11.2a)

- **New:** The preview carries light and weight beside its pixels. The window blends them with the same function as the export, so a new strength or threshold repaints and starts no job. *Show H-alpha only* shows the light in gray and never reaches a file.
- **Behavior:** Projects with an active layer use the CPU picture. A reduced preview averages the light by its weight. The overlap highlight is painted over the light.
- **Independent review:** Six findings on Tasks 5 and 6. Fixed: a blended picture could be blended again, a detail tile kept its last blend when the blend was switched off, and tests for both, for the window and for tiles that cross a border. Not changed: one shared cache slot for the picture with light and the light alone, because only the export window reads the other one, which costs one repaint of 54 ms.
- **Checked:** 10 tests of the preview, and the preview, worker, detail tile, viewport and photo color tests. The three OpenGL cases of the viewport were skipped.
- **Next:** Task 7, the command line.

### 2026-12-27: `project set-halpha` (Task 7 of R11.2a)

- **New:** `project set-halpha` marks and unmarks panels and sets strength, threshold and star light, always into a copy. `project validate`, `project export-photo` and `mosaic` name the H-alpha panels and those left out, with the reason.
- **Independent review:** One finding, fixed: `project validate --band` named a blend that the export of a single band does not have.
- **Checked:** 12 tests of the commands and the existing flow, placement and ground offset tests of the CLI.
- **Next:** Task 8, the desktop.

### 2026-12-27: H-alpha controls in the desktop (Task 8 of R11.2a)

- **New:** The switch *H-alpha* in the panel inspector, the role `H-alpha` or `H-alpha (left out)` in the panel list, and the section *H-alpha* in the preview settings with *Strength*, *Noise threshold*, *Star light* and *Show H-alpha only*. The export window names strength and panels.
- **Behavior:** A drag of *Strength* or *Noise threshold* repaints, and its end is one undo step. *Star light* starts a new preview. Marked panels that the last preview left out are named with the reason.
- **Independent review:** Six findings, all confirmed and fixed. The worst: taking a marked panel out of the sky raised an error; the mark is now removed. The gray view and the list of left out panels also survived the opening of another project.
- **Checked:** 13 tests of the window, breaking the code on purpose in 21 places (20 are noticed by the tests; the last one changes only transparent pixels), and the panel list, preview settings, export window, project history and photo color tests.
- **Next:** Task 9, acceptance on real data.

### 2026-12-27: Acceptance of the H-alpha blend (Task 9 of R11.2a)

- **Tests:** The full suite passes in 24 parts, run seven at a time. The skipped tests need OpenGL or data that is not in the data folder.
- **RAW reference** (two color stacks and `SHZ_3630.NEF`, 9,398 x 8,442 px): M8, M16 and M17 turn red, stars stay white, ground and horizon do not change. At 0 % the file has the pixels and levels of `main`. Green, blue and alpha are equal at 100 %, and red is never lower.
- **Four stacks:** The same, except one pixel of 79 million whose red is lower by 1 of 65,535 codes through rounding of the sRGB curve. Without masks the trees in the H-alpha stacks add light at the horizon. With masks it is gone and the fade has no step (at most 0.04 from pixel to pixel). *Auto masks* finds the trees in one H-alpha stack and misses the blurred ones at the edge of the other; that mask was drawn.
- **Time and memory:** The RAW export takes 48.8 s and 0.64 GiB with H-alpha, 22.5 s and 0.37 GiB without. The stacks take 52.3 s and 0.81 GiB, against 21.2 s and 0.34 GiB. The preview takes 1.9 s against 0.7 s, 8.7 s the first time, and a new strength 54 ms.
- **Overview against full size:** The mean light differs by 1 %. In empty sky it adds 0.35 of 255 codes in the file and 0.11 in the overview.
- **Smoothing:** 2.5 frame pixels stay. The same crop at 1.0 shows less faint nebula and more grain.
- **Desktop against CLI:** The files differ by at most 32 of 65,535 codes, in all three colors. The level of *Neutral shadows* is measured on two previews of different size (0.1846 and 0.1842). With equal levels the files are identical, as the tests check.
- **Other sets:** `pano16` and `panaroma1` give the same alignment report as `main`. Exports at 40 % have the same pixels; the headers differ only in the seconds of the tonal solve.
- **Held-out stars:** A fifth of the stars of the color frames was left out of Align. Between stack 2 and the H-alpha frames the offset is 0.40 to 0.47 px median and 1.4 to 1.5 px P95. Between stack 1 and them it is 0.67 to 1.03 px median and 3.6 to 4.3 px P95, above the limits of 1 and 3 px. The offset grows toward the edges of the H-alpha frame. At 100 % it leaves faint red dots beside a few stars there. Recorded as Q-092.
- **Not checked:** The window on a real screen (only offscreen pictures), OpenGL, and a packaged build.
- **Next:** The review of the whole branch, then a beta on the owner's word. The owner judges frame edges, stars, dust lanes, bulge and the range of *Strength*.


### 2026-12-27: Review of the whole H-alpha branch (R11.2a)

- **Review:** A fresh reviewer read all source changes and ran small checks. No critical finding, five important and six minor ones. The five and one minor were reproduced by tests and fixed; the other five are in Q-093.
- **Fixed:**
  - A second, noisier H-alpha frame turned its noise into red blotches. The noisiest frame now sets the threshold.
  - A preview blended frames without a photo profile, which the export then refused. Both now leave such a frame out and give the reason.
  - With a linear color picture the controls did nothing and claimed to work. The reason is shown now.
  - With all panels marked the window gave no reason. It asks for a color panel now.
  - *Auto Sky Mask* threw away the mask of a marked panel.
  - A marked panel whose mask has no sky vanished without a word.
- **Real data after the fixes:** The RAW reference has the same gain and noise as before. With the two H-alpha stacks the noise is 0.0016 instead of 0.0012 at the same gain, so faint light is cut a little earlier. Their export was not repeated. *Auto masks* now masks the marked stack with trees.
- **Corrections to the acceptance entry:**
  - Two criteria of the plan are not met as written: the held-out stars against stack 1 (Q-092), and the same file from desktop and CLI (up to 32 of 65,535 codes apart with *Neutral shadows*).
  - Stack 2 and the second H-alpha stack shared only 2 check stars, so that pair could not be measured.
  - The RAW reference had not been checked with a mask. The NEF shows blurred branches at its left edge, which *Auto masks* misses. In a 1600 px preview without a mask they add no visible light: the 99th percentile is 1% of the way to white at 50 %. With a drawn mask the area is left out and the fade has no step (at most 0.021).
- **Merge with `main`:** `main` got the grid fit and the projection names meanwhile. Text conflicts are in this file and in the imports and constants of `preview_settings_panel.py`. One place merges without a conflict but needs a change: `_frames_itself` in `ui/preview_state.py` picks the sky frame from `sky_indices()`, which includes H-alpha panels. It has to use `color_indices()`, with a test.
- **Checked:** 113 tests of the H-alpha code, `ruff`, `mypy` on `src`, and the full suite again in 24 parts, without a failure.
- **Next:** The owner decides on the merge and a beta.


### 2026-12-27: List of later improvements for the H-alpha blend (Q-094)

- **Requested:** The owner asked for a comparison with the usual PixInsight methods, and then to keep the possible improvements as later work.
- **Added:** [Q-094](questions_open_topics.md#q-094---later-improvements-of-the-h-alpha-blend) with nine points in a suggested order. Documentation only, no code changed and no test run.
- **Next:** The owner chooses after the beta.


### 2026-12-27: H-alpha trial on `pano_003`, and measurements for stacking (Q-080, Q-095)

- **Requested:** A trial of the H-alpha blend on the owner's folder `pano_003`, then stacking as the next plan.
- **H-alpha trial:** Four single camera RAW frames, one color and one H-alpha frame for each of two directions. All were linked and anchored; the two frames of one direction agree within 0.38 px median and 1.1 px P95. Exports of 8,797 x 6,752 px took 39 s with H-alpha and 14 s without. Green, blue and alpha are equal and red is never lower. M8, M16, M17 and Sh2-54 turn red and Sh2-27 is faint. Stars at three places at full size show no red dots.
- **Found:** *Auto color* leaves the sky green (Q-095). `project set-halpha` prints "mask none" for a marked panel that has its mask; only the text is wrong. Align is very slow with many frames of one direction.
- **Stacking:** Measurements and the owner's decision are in [Q-080](questions_open_topics.md#q-080---stacking-support). No product code was written.
- **Next:** The owner chooses the approach, then the design document.


### 2026-12-27: Stacking design written (Q-080)

- **Requested:** The owner chose one stack per direction before the mosaic (approach A).
- **Changed:** [Design](docs/superpowers/specs/2026-12-27-stacking-design.md) with calibration on the sensor mosaic, registration to one frame, a sigma rejection that works from 3 frames, a FITS stack file that opens like camera RAW, and acceptance on two real sets.
- **Checked:** Throwaway trials on 16 Rho frames with masters and 16 Bolu frames. The first form of the rejection cut star peaks; the design uses a corrected one. It took 41 and 52 s for 16 frames. With 3 frames a faint rest of a bright trail can stay. Not measured: 84 frames, the comparison with PixInsight, and the noise that the masters add.
- **Approved:** The owner approved the design on 2026-12-27 and asked not to start coding yet.
- **Next:** The merge of `halpha-blend`, then the implementation plan. Coding waits for the owner's word.


### 2026-12-27: Merge of the H-alpha blend

- **Requested:** The owner approved the stacking design, asked to wait with its code, and asked for the merge.
- **Merged:** `main` with the grid fit and the projection names into `halpha-blend` (`617de28`), then the branch into the local `main`. Not pushed and in no beta.
- **Fixed in the merge:** The offer to fit a grid after a projection change now follows the frame of the color panels. Before, marked H-alpha panels in another frame could suppress it. A test failed before the change and passes after it.
- **Checked:** The full suite in 24 parts at `617de28`: 1974 passed, 47 skipped, none failed. Ruff on `src` and `tests`, and mypy on `src`, pass.
- **Not checked:** A visible window on the second monitor, OpenGL and a packaged build.
- **Next:** Owner: push and a beta to judge the H-alpha blend. Lead: the implementation plan for stacking (Q-080), without code until the owner's word.


### 2026-12-27: Local beta 0.5.0b11

- **Requested:** Push and a beta. The owner then asked for no trials.
- **Pushed:** `main` up to the version commit `a71d69c`, and the later commits with this entry.
- **Built:** `dist/AstroMosaic-0.5.0b11-windows-x64/AstroMosaic.exe` (SHA-256 `94388DBB18126F6D4243ADAE9C8BF8537F42163FAF300830AACE785EA5AA3806`) and `dist/astromosaic-cli-0.5.0b11-windows-x64/astromosaic-cli.exe` (`351DFC6BBAE5EF58CB05B869DA86C00C6A5729A651497C2158AE194ACB11BE9D`) from a clean worktree at `e2a3e83f11feff17376ed4f4b766ac021452a4fa`, each with `BUILD-INFO.json`. [Release notes](docs/releases/0.5.0b11.md)
- **Fixed for the build:** The build script asked for the module `imagecodecs._jpeg8`, which does not exist; the JPEG codec is `_jpeg`. No package had been built since that line was added.
- **Checked (source):** The full suite passed at `617de28` (previous entry). Since then only documents, the version and the build script changed.
- **Checked (package), without running it:** The version in the package metadata, the source commit, the launcher checksums, the number of files, the star catalog and the JPEG module.
- **Not checked:** The package was never started. The CLI check, the desktop check on CPU and OpenGL, the window title and the H-alpha blend in the package are open. The JPEG export is the first thing to try, because its module is new in the package.
- **Kept:** 0.5.0b8 to b10 stay in `dist/` until 0.5.0b11 is checked. The build worktree and its environment were removed.
- **Next:** Owner: try 0.5.0b11 with H-alpha frames. Lead: the implementation plan for stacking (Q-080), without code until the owner's word.
