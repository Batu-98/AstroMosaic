# Phase 3D Foreground Tags and Sky Masks

## Desktop Workflow

1. Use **Add Panels** to import FITS or linear TIFF sources. The app checks each panel for a horizon in a background job. Under **All properties**, the foreground columns show the suggested and effective classifications. **Panel → Check Foreground** repeats the check for the selected panel.
2. Use **Panel Settings → Foreground tag** to mark an undetected mixed panel or declare a panel **Sky only**. A saved manual tag takes precedence over later suggestions. Mixed or uncertain panels need a mask for sky jobs. Select **Sky only** for a false positive.
3. Right-click a panel in the list and choose **Auto Sky Mask** to detect the sky. **Edit Sky Mask** opens the saved selection or a blank editor. The **Sky mask** column in **Overview** shows when a mask is needed, edited, or attached. The same actions are available from the **Panel** menu.
4. Review the proposed sky in the resizable editor. Drag **Trace Horizon** to select everything above a boundary, or use **Paint Sky** and **Erase Sky** to refine the selection. The brush outline follows the pointer at the selected radius. **Reset Edits** restores the saved selection or the blank starting state.
5. Choose **Apply Mask** and save the project. All remaining valid pixels become foreground for a new or changed edit. Applying a split also clears a previous **Sky only** override. The mask appears when the project reopens. Preview and export use the edited selection. A new mask change clears the cached mosaic preview.

For a panel with no sky, use **Trace Horizon** along the top edge and choose **Apply as Foreground Only**.

The mask can also come from an existing binary FITS file in **Panel Settings**. Applying edits to the FITS mask overlay replaces its attachment in the project with the editable grid. The original external mask file stays on disk. Keep the full-resolution FITS attachment when its precise pixel boundaries are required.

## Solve a Saved Project Panel

For a panel that needs a WCS, pass the saved `.astromosaic` file and the panel's one-based number to `solve`. Add the local catalog options described in the [offline solver setup](phase-2.md#offline-solvers).

```shell
poetry run astromosaic solve night.astromosaic --panel 2 --gaia-catalog catalogs/gaia/stars-gaia.bin --hint 250.42 36.46 --scale 1.007 -o panel-2.wcs.json
```

Attach the result under **Panel Settings → WCS sidecar**. The saved sky selection applies to star extraction and solver staging. A sidecar created for a previous sky selection is rejected. Solve and attach a new sidecar after changing that selection, or clear the attachment if the panel already has a valid embedded WCS.

## Mask Geometry and Limits

The detector checks an area-averaged luminance thumbnail of up to 128 cells on its longest side. A separate job proposes a mask on an editing grid of up to 384 cells. The heuristic looks for a supported horizon extending across neighboring columns. It measures contrast relative to the luminance range of each column and searches down to the last row with enough ground-side samples. It can miss small, rotated, or ambiguous terrain and can flag other strong horizontal transitions. Review the proposal or trace and paint the mask manually for those cases.

Each grid cell covers the original pixel rectangle between adjacent integer grid edges. Labels are independent of scientific intensity and input validity. Sky and foreground processing intersect their respective labels with valid source pixels. Proposals reserve a band around the horizon and omit poorly supported columns from sky. Strong edges get a narrower margin. Applying a changed selection assigns the complement to foreground. Existing project masks with a third label retain their saved selection until edited.

The worker reads bounded source tiles one at a time. It reserves 128 bytes per thumbnail cell for thumbnail and proposal buffers, then reduces the tile size if source decoding or the remaining budget requires it. A square 384-cell label grid uses 144 KiB before manifest encoding. The editor and automatic check can be cancelled between source tiles.

## Windows Verification

- Low-contrast, irregular injected horizons were classified on mono FITS and compressed RGB TIFF. On the named fixtures the proposals did not assign ground to sky or sky to foreground. A partial horizon was flagged as uncertain, and a smooth sky gradient received no foreground suggestion. Tests also cover tile edges, invalid samples, budget rejection, and cancellation. [Mask tests](../tests/numerical/test_masking.py)
- Native Qt tests exercised the foreground scan, a manual tag surviving a recheck, cancellation of a proposal, painting a proposed mask, tracing a missed horizon, and reopening both saved edits. The source bytes remained unchanged. [Desktop tests](../tests/integration/test_desktop_project.py)
- The project-panel CLI excluded injected ground features from SEP measurements and used neutral values in the masked ASTAP staging file. Preview reused the sidecar for the saved mask and rejected it after a sky edit. The three-panel refinement kept the same stellar and background acceptance thresholds and output as a supplied mask with the same selection. [Solver tests](../tests/integration/test_offline_solve.py) · [Refinement tests](../tests/numerical/test_refinement.py)
- On the 3267 × 3274 M13 DSS input, the 128-cell check found no horizon in the original and detected the injected foreground in the mixed copy. The scans took about 0.9 seconds per FITS file and the mixed proposal took about 0.8 seconds in the final run. The proposal retained 99.27% of the known sky and left 1.04% of the source unclassified, with no swapped labels. Hinted ASTAP 2026.11.01 with D05 solved the project panel. Its WCS differed from the solution using the full-resolution reference FITS mask by at most 0.0072 arcseconds across five samples. [Reference source and solver setup](phase-2.md#windows-solver-evidence)
- Hinted Gaia DR3 exhausted its match search on that masked M13 copy. ASTAP with D05 provided the verified WCS for this case.

## Beta 34 sky-mask replay

The two original Test1 TIFFs were replayed using their 384-cell source thumbnails and the saved mask from the plate-solve diagnosis. The percentage of the reference sky selected by the automatic proposal increased from 37.5% to 98.0% on panel 1 and from 73.4% to 100.0% on panel 2. The Test1 reference uses a conservative sky crop, so these percentages measure recovery of the reference selection. Extending the search into the former bottom 6.25% cutoff accounted for the measured improvement on this pair. The 128-cell scan classified both panels as mixed. Both M17 FITS controls remained sky-only and offered no proposal.

The copied Windows desktop opened each panel's automatic proposal from the row menu on the secondary display. Each editing canvas measured 1418 × 779 px. A native screen capture showed the brush outline over the overlay. The app applied, saved and reopened the two masks. Both saved label grids matched the source detector's sky selection and its foreground complement. The copied CLI reported the matching version and validated both M17 sky panels. [Windows build records](windows-release.md#verification-status)

The Paranal and PA4 replays still show gaps or false sky over some structures and strongly lit terrain. Review those proposals in the editor. A focused low-horizon regression reproduces the previous search failure and checks ground exclusion with the updated search. [Complex terrain follow-up](../questions_open_topics.md#q-043---automatic-sky-masks-on-complex-terrain)

Beta 35 repeated both Test1 masks in the copied desktop. The first proposal still left a narrow gap at the right edge. The app also saved panel 2 as foreground only after tracing across the top boundary. The saved manifest retained panel 1's mask and excluded panel 2 from the sky layer. [Windows build records](windows-release.md#verification-status)

## Test1 plate-solve input

The saved Test1 project has an authored sky mask for both panels. The solver reads source-sized tiles and intersects the original validity map with the current sky selection. An applied edit is available to plate solving as soon as the desktop accepts it. Saving the project preserves the selection across sessions.

ASTAP receives a temporary 4040 × 6064 monochrome FITS with 32-bit floats. For these RGB TIFFs, the valid sky samples come from the original green channel. A single median sky sample level fills the excluded area while the image keeps its original pixel coordinates. The replay checked every staged pixel. It retained 23,208,929 samples on the first panel and 22,546,477 on the second, or 94.74% and 92.03% of their respective frames. Seiza/Gaia uses image-space star positions and fluxes measured locally with SEP from the same valid green sky samples. The solve runs against local catalogs.

With the saved beta 35 desktop settings, neither Test1 panel had embedded or attached WCS. TIFF EXIF supplied 50 mm focal length. Pointing, effective pixel pitch, and plate scale were unavailable. Both panels skipped hinted solving. ASTAP selected D20 and timed out after its 25-second blind search limit on each panel. The Seiza/Gaia blind search then reached its 30-second limit on each panel. No candidate reached validation, and the replay produced no sidecar. The saved project and both input TIFFs matched their original checksums. [Open recovery questions](../questions_open_topics.md#q-044---test1-masked-panels-time-out-in-blind-search)

### Test1 optical hint trial

The exported TIFFs identify a Nikon Z 6II and Sequator. They retain the focal length and print resolution tags. They contain no usable focal-plane pixel pitch or plate scale. Nikon's FX sensor dimensions and large image size imply a nominal pitch of about 5.94 µm. The Test1 TIFFs have a different raster size, so the nominal pitch was used as a search hint and its applicability to the processed pixels remains unverified. [Nikon specifications](https://onlinemanual.nikonimglib.com/z7II_z6II/en/15_technical_notes_08.html)

Setting both pixel-size overrides to 5.94 µm in a project copy yields about 24.50 arcsec/pixel from the embedded 50 mm focal length. ASTAP receives a vertical field of view of 39.62°. The hinted Seiza/Gaia route also requires pointing.

ASTAP D20 returned a candidate on the first panel with 185 unique matches. Strict edge validation rejected it with held-out outer support in two sectors. ASTAP found no candidate on the second panel with this field-of-view hint. Both blind fallback searches again timed out on each panel. The project and TIFF checksums matched after the trial.

### Test1 edge-support controls

With the same first panel, saved mask, and automatic beta 36 camera pitch, a local control without the strict edge requirement accepted a TAN fit. It retained 185 unique matches and 37 held-out matches. The outer 10 held-out stars covered only two sectors. The strict policy requires three sectors. Whole-field held-out P95 was 1.684 native pixels, and the edge P95 was unavailable. The control is suitable for evaluating a preview or obtaining a pointing seed.

Using the TAN center at ICRS (259.36772°, −23.24248°) and the catalog pitch as hints still left the local Gaia search with eight candidate matches and a 0.029 false-match probability when the probe budget ran out. The strict test produced no accepted solution. The next comparison can use a confirmed unstacked reference or regional sky matches, including held-out matches near the usable edges, and can use shared stars to seed panel 2. Keep the panel's measured geometry and the preview-only control distinct.

### Test1 panel 1 nine-tile solve

Split the 4040 × 6064 source into nine disjoint native crops, with widths of 1346–1347 and heights of 2021–2022 pixels. All 24,498,560 staged samples matched the masked green source view, including 23,208,929 valid sky samples. Independent catalog searches used approximate tile centers and local scale from the panel TAN as hints. The center tile solved through ASTAP D20 with SIP-3 and 406 unique matches. Its held-out P95 was 0.300 px overall and 0.297 px at the edges. The upper row and middle-left tile returned no solution. Middle-right and the three bottom tiles had candidates rejected by the held-out checks.

A separate local catalog refit seeded with the translated full-panel TAN accepted SIP-3 in the center, middle-right and bottom-center tiles. Their held-out overall P95 values were 0.287, 0.256 and 0.600 px, and their edge P95 values were 0.280, 0.244 and 0.475 px. All three met edge support for their own tile. Four remaining tiles failed catalog association and two failed held-out accuracy. The run left the TIFF and project checksums unchanged. Local inputs, reports and WCS artifacts are under `output/test1-plate-solve-diagnosis/panel1-3x3/`. Each WCS uses its own tile coordinate system.
