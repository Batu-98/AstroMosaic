# Nightscape Regression Set

The fixed regression set for stages R1–R7 of the [reorientation plan](core_base_update.md#10-validation-approach). File hashes are in [`tests/fixtures/regression_set.json`](../tests/fixtures/regression_set.json), written by [`tools/regression_manifest.py`](../tools/regression_manifest.py). Source images stay local and outside version control. The manifest records file names, sizes and SHA-256 only.

## Sets

| Set | Files | Purpose | R0 baseline (2026-11-29) |
| --- | --- | --- | --- |
| Test1 | `tests/test1.astromosaic` with `s50_p1.tif` and `s50_p2.tif` (4040 × 6064 RGB TIFF, Nikon Z 6II, 50 mm, masks saved in the project) | Primary gate. Panel 2 is placed from Panel 1 through their star link, without a blind search; its catalog match is attempted from the predicted pose. | Panel 1 solved hinted in 17 s; Panel 2 failed; 91 s; no merge. R3 (2026-11-30): both panels anchored and catalog-matched in 38.6 s; full-resolution export 6.9 s warm. |
| `pano16` (main development set since 2026-12-04) | Five Sony A7R (ILCE-7R) ARW panels in `data/pano16/` (7360 × 4912, 24 mm full frame, 8 s, ISO 2500, one row with mountains and a tree) | Day-to-day development: star links, tonal seams, feathering, terrain at the horizon; fast enough to run on every change | First run 2026-12-04: all 5 panels star-linked and placed in 30 s (link P95 ≤ 0.9 px, unanchored); sky export 2681 × 1463 in 25 s, seam steps P50 1.8%, P95 2.8%. |
| `panaroma1` (reserve) | 23 Nikon D5300 NEF panels in `data/panaroma1/nef-raw-files/` (24 mm, f/4, 10 s, ISO 6400, three rows, 18 minutes) | Camera RAW, multi-anchor placement, sky-only upper row, sky rotation, vignetting and seams | 10 of 23 solved; 10-panel export 492 s with non-default output limit and units flag. |
| Public Dead Tree 20 mm | Four linear TIFFs from Nikon Z 6 NEFs ([preparation](public-test-data.md#prepare-the-wide-angle-tiffs)) | Short focal length, strong distortion | 0 of 4 solved (blind search timed out). |
| Public Milky Way Tree 35 mm | Three linear TIFFs from Nikon D750 NEFs | Wide-field control | 0 of 3 solved (one rejected at 5.17 px P95, two timed out). |
| Fisheye or ultra-wide | Not yet supplied | Projection types and refraction | No baseline. |
| Legacy M31 FITS control | The two-panel M31 project used in [Q-035](../questions_open_topics.md#q-035---desktop-panel-import-and-sky-preview-latency); not yet located | Maintained scientific path | No baseline. |

The R0 baseline ran on an Intel Core i5-14600K (14 cores, 20 threads), 63.7 GiB RAM, NVIDIA RTX 4070 and NVMe SSD, with the current source build, local Gaia DR3 and ASTAP, a scale hint only, no sky masks and a 120 s panel budget. The `panaroma1` NEFs were developed outside the application for this baseline only. `pano16` is the main development set and `panaroma1` the reserve for multi-row and larger runs; until camera RAW import lands, both are developed with the same [preparation tool](../tools/prepare_owner_nef_baseline.py), which accepts NEF and ARW:

```powershell
$env:PYTHONPATH = '.tooling/phase8d-wide-angle;.'
.\.venv\Scripts\python.exe -m tools.prepare_owner_nef_baseline data/pano16 output/r0-baseline-pano16 --set-name pano16 --expect 5
```

The project `data/pano16/pano16.astromosaic` (not versioned) points to `output/r0-baseline-pano16/linear/`. [Baseline entry](../progression.md) · [NEF preparation](core_base_update.md#r0--reorientation-records)

## Record and check

Record the manifest once the local files are in place, and check it before each stage gate:

```powershell
.\.venv\Scripts\python.exe -m tools.regression_manifest record
.\.venv\Scripts\python.exe -m tools.regression_manifest check
```

A set whose folder is absent is recorded as `missing`. Record again after a set is added or replaced, and note the change in `progression.md`.

## Metrics per stage

For every set, record in a small JSON report: residuals, anchor statuses, seam steps, timings, peak memory, a fit-to-window PNG and two 100% crops at the seams. The owner's visual review of these images is part of each stage gate. [Success measures](core_base_update.md#22-success-measures)
