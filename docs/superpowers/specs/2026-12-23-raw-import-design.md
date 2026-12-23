# Camera RAW import

Deferred item of stage [R1](../../core_base_update.md#r1--fast-render-core), tracked in [Q-009](../../../questions_open_topics.md#q-009---dual-fits-and-tiff-workflows-and-camera-raw-import). The owner chose the approach on 2026-12-23. Status: approved by the owner on 2026-12-23. [Implementation plan](../plans/2026-12-23-raw-import.md).

## 1. Intent

Nightscape panels start as camera RAW files. Today the owner develops them to TIFF outside the application before building a project. RAW import lets a project use the NEF or ARW files directly.

It also removes one known error. The external development clips values below the black level to zero, which raises blue in dark corners ([Q-075](../../../questions_open_topics.md#q-075---r5b-multiband-against-the-remaining-panel-pattern)). On the one NEF tested, the clip explains about half of the blue excess there. RAW import is therefore not expected to remove the panel pattern alone.

**Goals**

- Add RAW files like any other panel, in the desktop and the CLI.
- Keep values below black, so dark sky keeps its color.
- Never change the original file.

**Non-goals:** dark, flat and bias calibration; hot pixel removal; lens distortion correction; highlight reconstruction; RAW output; moving existing TIFF projects to RAW; stacking.

**This fails if** an image is wrong without a message, for example a color cast on a camera nobody tested, or if TIFF, FITS and XISF projects change in any way.

## 2. Findings (2026-12-23)

Measured with rawpy 0.28.0 (LibRaw 0.22.2) on the owner workstation, outside the application.

- **Values below black can be kept.** LibRaw clips when it subtracts the black level. With `user_black=0` it subtracts nothing, so the full black level stays in the data as a pedestal through demosaicing. It is subtracted afterwards in float32.

| File | Channel means against the mosaic, center and corner | Samples at 0 |
|---|---|---|
| Nikon D5300 NEF | within 1.0% | about 0.001% |
| Sony A7R ARW | within 0.9% | about 0.0005% |

  In the NEF corner blue should be 88.7 raw counts. An earlier run with a smaller pedestal gave 89.3; the usual clipped development gives 96.3. A small synthetic Bayer DNG gave 639.5 for 639.7. A second one with a different black level per channel showed that LibRaw leaves each channel's own level in the data, so the pedestal is per channel.
- **Cost.** Development took 0.6 s (24 MP) and 0.8 s (36 MP), with a peak of 399 and 584 MiB for the whole process, about 16 bytes per pixel.
- **Highlights.** LibRaw normally scales the white balance so the smallest multiplier is 1, which clips red at 42% (D5300) or 36% (A7R) of the sensor range. An as-shot white balance applied later could not bring that back: its highlight ceiling on the D5300 would be 0.43 of full scale. With `HighlightMode.Ignore` the largest multiplier is 1, only the sensor's own saturation clips, and the ceiling is 1.0 for both white balances. One raw count still spans at least 1.4 stored steps. Accuracy and time stay the same.
- **Saturation level.** The NEFs saturate at 16383, the reported white level. The ARWs reach 16596, slightly above it.
- **White balance.** The camera's daylight multipliers are the same in all 23 NEFs and in all 5 ARWs. The as-shot values differ between the ARWs.
- **Metadata.** rawpy gives exposure time, aperture, ISO and focal length. It does not give the camera model; tifffile reads that from NEF and ARW. The camera catalog already has the pixel size of both cameras.
- **Packaging.** The Windows wheel is 2.4 MB unpacked and carries its license files (rawpy MIT, LibRaw LGPL-2.1 or CDDL-1.0). The project is GPL-3.0-only.

## 3. Approaches

| | How it works | Trade-off |
|---|---|---|
| **A. RAW stays the source (chosen)** | The project refers to the RAW file. Each panel is developed once into the per-user cache. | 145-220 MB of rebuildable cache per panel |
| B. Convert on import | An unclipped float32 TIFF is written and becomes the source. | Simplest, but 290-435 MB of permanent files per panel, and the link to the RAW file is lost |
| C. Develop in memory each time | Nothing is written. | 3.3 GB of memory for `panaroma1`, and development on every open |

The owner chose A because the original stays the source and the cache can be deleted at any time.

## 4. What the user sees

- **Adding.** *Add Panels*, drag and drop and the CLI accept `.nef`, `.arw`, `.cr2`, `.cr3`, `.dng`, `.raf`, `.orf`, `.rw2` and `.pef`.
- **First use.** The first preview or Align develops the panels with the normal progress and *Cancel*. Later opens read the cache.
- **Panel details.** They show *Camera RAW*, the camera model and, for a camera other than the D5300 and A7R, *not tested*.
- **Color.** A RAW panel is linear and needs no color profile. Its profile field shows *Camera RAW (linear)* and is disabled. A project-wide profile applies only to the other panels.
- **White balance.** Photo settings get one project-wide choice for RAW panels: *Daylight* (default) or *As shot, from panel N*. It is hidden when the project has no RAW panel. In the CLI it is `project set-photo --raw-white-balance daylight|as-shot:N`.
- **Unknown camera model.** The model cannot be read from every format (CR3 and RAF, for example). Such a panel shows *unknown camera, not tested*, gets no pixel size from the camera catalog and keeps the daylight white balance.
- **Orientation.** The camera's rotation flag is applied, so a portrait frame appears upright and automatic sky masks see the sky at the top.
- **Mixed projects.** RAW and TIFF panels may be used together.
- **Problems.** An unsupported file is refused when it is added, with its name and the reason.

## 5. Development

New module `astromosaic.io.raw`, without Qt. It imports rawpy only when a RAW file is opened. `open_panel` selects it by suffix and it implements `PanelSource`.

1. **Opening** reads metadata only: size after rotation, camera, exposure, focal length, black and white level, daylight and as-shot multipliers, and the camera matrix. Nothing is developed. LibRaw has to decode the sensor data to give these values (0.34 s for the NEF), so they are kept in memory and in the developed entry.
2. **Developing** happens on the first pixel read. LibRaw runs with AHD (its own method for X-Trans), 16 bits, linear, camera color, daylight multipliers, `HighlightMode.Ignore` (LibRaw then scales the largest multiplier to 1), `user_black=0` and the file's white level.
3. **Reading** a tile turns the stored values into linear sRGB in float32. For channel `c`, with `D` the stored value, `b[c]` the black level of the channel, `W` the white level, `m` the daylight multipliers scaled to a maximum of 1 and `w` the chosen white balance scaled to a minimum of 1:

```text
raw[c]   = D[c] * W / (65535 * m[c])
ceiling  = min over c of (W - b[c]) * w[c]
value[c] = min((raw[c] - b[c]) * w[c], ceiling) * 65535 / ceiling
RGB      = camera_to_srgb @ value
```

- `camera_to_srgb` is the inverse of the camera matrix times the sRGB matrix, with each row of the product normalized to sum to 1, as LibRaw does. Neutral stays neutral.
- The common ceiling makes clipped highlights white at 65535. With equal black levels the scale is the same as in the prepared TIFFs.
- Negative values and values above 65535 after the matrix are kept.
- **Clipped pixels stay valid.** The plan proposed marking them invalid, but that would cut holes into bright stars. A pixel counts as clipped when any channel reaches 99.9% of `ceiling` before the matrix; the margin covers the rounding of the stored values. The source reports these pixels separately, and star photometry excludes them the way it excludes 65535 in a TIFF today.
- **Black level.** `b[c]` comes from the file, per channel. The two green levels are averaged; both tested cameras have one level for all channels (600 and 512).
- **Self-check.** After development, each channel mean of a central block, black level included, is compared with the same block of the mosaic (before rotation), clipped highlights left out. The panel is refused with a message when the difference exceeds all of these: 1%, 4 raw counts and 15% of the pixel noise. AHD itself moves the mean by up to about a tenth of the noise, so a fixed limit would refuse very noisy panels; the two cameras differ by about 0.1%. This catches a LibRaw that subtracted the black level anyway. It cannot catch a wrong black level in the file itself, which is one reason for the *not tested* note.
- **Accepted files:** three-color Bayer or X-Trans mosaics with a known camera matrix. Monochrome, Foveon, four-color and already demosaiced files are refused.

GPS position, capture time and lens name are not used by any current step, so they are not read into the panel metadata, stored or logged.

## 6. Cache

- A *developed* entry lives in the existing decode cache folder: a uint16 array read through a memory map, plus an index with the values Section 5 needs. It is written to a temporary folder and renamed when complete.
- **Name:** `raw-<key>`, with an `entry.json` inside. The trim step then orders these folders by last use and does not delete them as invalid, and neither do older versions that share the cache folder. Trimming must rename a folder before deleting it, because on Windows the current step can leave an open entry half deleted.
- **Key:** path, size, modification time and a development version that includes the rawpy and LibRaw versions. The white balance is not in this key, because it is applied on reading.
- **Reduced levels** keep their current form. Their key adds the development version and the white balance, so a change rebuilds the levels, not the development.
- **Limit.** Developed entries count toward the 20 GiB limit. Entries of the open project are protected from trimming. `panaroma1` needs about 3.3 GB for development.
- **Cache turned off:** the same array goes to a temporary folder that is removed on close.
- **Disk full or unwritable:** the job stops with a message that names the folder and the space needed.
- **Memory.** A development reserves 20 bytes per pixel. Several run at once only while the working budget allows it; otherwise one at a time. If one does not fit, the message names the required budget.
- **Cancel** is checked between panels; one LibRaw call (about 1 s) finishes first.

## 7. Effect on the rest of the application

| Area | Change |
|---|---|
| Photo rendering | A RAW source resolves to linear sRGB with the origin `camera-raw`. The current "RGB UInt16 TIFF" check also accepts RAW. |
| Scientific rendering | RAW counts as linear RGB, like an untagged linear TIFF. |
| Exposure matching | Uses the RAW exposure data as for TIFF. |
| Masks, Align, tonal solve, GPU viewer | No change; they read through `PanelSource`. |
| RC Astro enhancement | RAW counts as linear, so BXT is allowed. The entry key adds the development version and white balance, so a change marks the panel *Stale*. |
| Alignment | A white balance change does not make it stale. |
| Manifest | Version 22 stores the white balance multipliers, the source panel and the camera model, only when the choice is not *Daylight*. Other projects keep their version. |

The as-shot choice applies to panels of the same camera model. Panels of another model keep their daylight values, and the panel details say so.

## 8. Testing

- **Synthetic (CI).** A small Bayer DNG written by the test covers equal and per-channel black levels, noise below black, both white balances, clipping, a dark panel that must pass the self-check, rotation, refusal, the self-check, cache reuse, cancellation and an incomplete entry. LibRaw found no camera matrix in the first trial file, so the tests need either a camera name LibRaw knows or a matrix supplied by the test.
- **Real files (local).** One NEF and one ARW against their mosaics and prepared TIFFs, skipped when the files are missing.
- **Regression.** The current TIFF, FITS and XISF tests pass unchanged.

## 9. Acceptance

1. All 23 `panaroma1` NEFs and 5 `pano16` ARWs import with correct size, orientation, exposure and focal length, and their SHA-256 values stay the same.
2. Channel means in a center and a corner block are within 1.5% of the mosaic for one file of each camera, and at most 0.01% of the stored samples are 0.
3. `panaroma1` develops once in at most 30 s in total. A second open develops nothing.
4. Both sets run from RAW to a finished export. Alignment links as many panels as with the TIFFs.
5. Desktop and CLI exports are bit-identical, also after the cache is deleted.
6. The Q-075 residual is measured again on RAW panels and recorded. This is a result, not a pass limit.
7. The owner compares RAW and TIFF exports of both sets by eye.
8. The packaged Windows build opens both cameras and includes the rawpy and LibRaw notices.

## 10. Delivery

1. **Reader and cache:** `io.raw`, developed entries, `open_panel`, `inspect`, dependency and lock file, tests. An ADR records the decision.
2. **Pipeline and CLI:** photo path, exposure data, saturation, enhancement key, project creation, end-to-end run on both sets, and the repeated Q-075 measurement.
3. **Desktop:** file filter, drag and drop, panel details, profile field.
4. **White balance choice:** setting, manifest version 22, CLI and desktop.
5. **Package:** build script, notices, checks and a beta.

Steps 1 and 2 are numerical work for the lead session. Steps 3 and 4 are mostly wiring and suit the `agy-team` skill.

## 11. Calls made while writing

These were not discussed with the owner and can be changed:

- The list of accepted extensions, and refusing rather than guessing for unusual sensors.
- The self-check limits and the 1.5% and 30 s acceptance limits.
- *As shot* takes the values of one chosen panel. Free temperature and tint sliders are left out.
- Three points differ from the [plan text](../../core_base_update.md#4-data-handling-and-caches): clipped pixels stay valid instead of being flagged in the validity data; daylight is the default white balance instead of the camera's as-shot value; GPS, capture time and lens name are left out until a step needs them. The plan is updated when this document is approved.
