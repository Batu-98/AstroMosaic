# R9: RC Astro panel enhancement

Planned stage [R9](../../core_base_update.md#r9--rc-astro-panel-enhancement). The owner asked on 2026-12-15 for BlurXTerminator and NoiseXTerminator support for users who have installed the stand-alone RC Astro CLI. [ADR-0044](../../adr/0044-external-rc-astro-enhancement.md) records the decision. Open items: [Q-072](../../../questions_open_topics.md#q-072---r9-rc-astro-enhancement-open-items).

## 1. Intent

Nightscape panels are noisy (short exposures, high ISO), and wide lenses smear stars toward the corners. Today the owner denoises panels in PixInsight before building a project: the master test set `pano16-denoise` is `pano16` after PixInsight. R9 moves that step into AstroMosaic for users who own RC Astro licenses. The panel opens as before, AstroMosaic runs BlurXTerminator (BXT) and NoiseXTerminator (NXT) through the user's own RC Astro CLI, and Align, preview and export use the enhanced pixels. The original files are never changed.

R9 adds no image-processing algorithm of its own. It is an adapter to an external, user-installed, licensed tool, in the same way as the ASTAP adapter (`astrometry/astap_probe.py`).

## 2. Findings that shape the design (2026-12-15)

Checked on the owner workstation with RC Astro CLI 2.7.0 (build 829, 2026-12-08), installed in `C:\Program Files\RC-Astro\CLI\rc-astro.exe`. BXT (ML5) and NXT (ML3) are licensed there; StarXTerminator is not.

- **Built for host applications.** The CLI ships an integration guide (`README-DEVS.md`, schema version 6):
  - `rc-astro --json` prints the products, their license status and the compute devices.
  - `rc-astro <product> --json` describes every parameter (flag, range, default, layout, conditions).
  - `rc-astro <product> <input> -o <output> --json` streams NDJSON events on stdout: `info`, `status` (`initializing`, `saving`, `complete`), `progress` (percent, MP/s, ETA), `warning`, `error`.
  - Exit code 0 means success and 77 means the product is not licensed. Other failures use 1 or, for usage errors, 100–114.
  - `--host <name-version>` identifies the integrating application. It needs schema version 6 or later; older CLIs reject it.
  - `--device auto|cpu|gpu|gpuN` selects the device; `rc-astro --device --json` lists them.
- **Formats.** It reads and writes TIFF, FITS, XISF, PNG and JPEG and never changes geometry. A same-format write keeps the sample type and metadata (FITS headers and XISF properties, TIFF ICC). It refuses alpha channels, tiled TIFF, FITS extensions and more than three channels.
- **Value range.** Floating-point FITS and TIFF samples outside [0, 1] are rescaled into [0, 1] with a warning, and negative integer counts are clamped to 0. Output is always in [0, 1]. This conflicts with [AGENTS.md §5](../../../AGENTS.md#5-image-data-and-accuracy) unless AstroMosaic scales the data itself (Section 4).
- **Speed.** A 1024 × 1024 float32 RGB crop of `pano16-denoise` took 3.5 s with NXT and 2.8 s with BXT `--correct-only` on the RTX 4070 (DirectML), including model load. Output was float32 with the same geometry. A full 7362 × 4920 `pano16` panel (R9.2, 2026-12-15) took 61–70 s in total: BXT 36–40 s, NXT 16–20 s, the rest reading and writing. AstroMosaic's peak working set was 0.94 GiB (the CLI process not included), and the cache entry was 0.44 GiB.
- **License terms (`LICENSE.txt`).**
  - Clause 7 forbids redistributing any part of the software, including models.
  - Clause 5 forbids processing images for others as a service.
  - Clause 10 forbids using its outputs to create, train, fine-tune or validate machine learning models or image-processing systems.
  - Calling the CLI from another application is the documented use: Siril and AstroWizard do so.

## 3. Scope

1. **CLI adapter** (`astromosaic.external.rc_astro`, Qt-free).
   - Find the executable in this order: user setting, `PATH`, `%ProgramFiles%\RC-Astro\CLI\rc-astro.exe`.
   - Read `rc-astro --json` once per session: `schemaVersion`, `cliVersion`, products with license status and `mlVersion`, and devices. Warn but continue when the schema version is newer than the pinned 6. Disable the feature with a clear message when it is older than 3, which has no event stream.
   - Run one product on one file and turn the NDJSON events into `JobContext` progress. Map exit code 77 to an "activate this product in RC Astro" error, and any other non-zero exit or `error` event to a failure that names the CLI message.
   - Cancel by terminating the process and its children. Always pass `--json --no-banner --overwrite` and `--host AstroMosaic-<version>` (only when the schema version is at least 6).
2. **Enhancement step** (`astromosaic.pipeline.enhancement`, Qt-free).
   - For one panel: decode it the same way the render path does, prepare a temporary input (Section 4), run the enabled products in a fixed order (BXT, then NXT), and read the result back.
   - Undo the value mapping, apply the sky-mask blend for BXT (Section 5), and store the result in the enhancement cache (Section 6).
   - Panels run one at a time, because the GPU is shared with the viewport and the CLI already uses all of it.
3. **Pipeline integration.** A panel with enhancement enabled opens from its cache entry instead of its decoded source. This applies to every consumer: Align star detection, tonal fit, preview, GPU scene and export. Sections 6 and 7 cover the keys and staleness.
4. **Project settings** (manifest version 21). A project-level `enhancement` block holds:
   - `enabled`
   - the BXT settings: `correct_only`, `sharpen_stars`, `adjust_star_halos`, `sharpen_nonstellar`, `auto_nonstellar_radius`
   - the NXT settings: `denoise`, `denoise_color` (optional), `iterations`. One strength is sent as `--denoise`. A separate color strength is sent as `--denoise-intensity` and `--denoise-color`, because the CLI refuses `--denoise` with `--denoise-color` (found in R9.2).
   - a per-panel exclusion list

   Defaults: enhancement off. BXT runs with correct-only and sky only. NXT runs at `denoise` 0.75 with no separate color strength. Older manifests load with enhancement off. The executable path and the device are per-user settings, not project settings.
5. **Desktop.**
   - **RC Astro preferences page.** It shows the executable found, the CLI version, the license of each product and the device picker. It has *Browse…*, *Re-check* and *Open RC Astro account* (the URL from `activationUrl`).
   - **Enhance tab of the inspector dock** (owner request 2026-12-19, replacing the Enhance Panels dialog; Tools → Enhance Panels… opens it). A compact *RC Astro* section holds the project-wide BXT and NXT controls, which commit on edit, and *Run*, with progress and *Cancel* in the main window. Panels are chosen by selecting rows in the panel table (multi-selection) and turned on or off with *Use enhanced version*; the tab shows the selection's states. The dialog's cache size estimate and per-panel BXT note are not shown yet.
   - The panel table shows an *Enhanced*, *Stale* or *Missing* badge.
   - When no CLI is found, the menu item stays visible but disabled, and its tooltip says how to install the CLI.
   - Undo and redo cover the settings change. They do not undo the cache.
6. **CLI.**
   - `astromosaic tools rc-astro` prints the detection, versions, licenses and devices as human text or `--json`.
   - `astromosaic project set-enhancement <project> [--off] [--bxt/--no-bxt] [--bxt-correct-only] [--sharpen-stars X] … [--nxt/--no-nxt] [--denoise X] … [--exclude-panel N]` changes the settings.
   - `astromosaic project enhance <project> [--rc-astro PATH] [--device D]` builds the cache with progress, or `--json`.
   - `mosaic` and `project export` build missing entries first when the CLI is available.
7. **Reporting.** The export record (CLI JSON and export metadata) names the products, their settings, the CLI version and model versions, and which panels were enhanced. FITS and XISF exports carry them as `HISTORY` text.

Out of scope:

- StarXTerminator and star/starless layers.
- Running NXT on the finished export (Q-072 item 2).
- A user interface generated from the CLI's parameter document. R9 hand-codes the listed controls and uses the document only to check ranges and defaults.
- Parallel panel runs.
- GraXpert or other back ends. The adapter interface stays small, so a second back end can be added later.

## 4. Input preparation and the value range

The CLI cannot read the inputs as they are: camera RAW is developed outside the application today, masked TIFFs carry alpha, and linear TIFFs may carry a misleading sRGB tag ([Q-054](../../../questions_open_topics.md#q-054---linear-pixinsight-tiffs-tagged-srgb)). AstroMosaic therefore always writes its own temporary file:

1. **Read** the raw full-frame source, the reader that `open_panel` yields without a sky or ground selection, in strips. Use the float32 stored samples, mono or RGB, without alpha. Photo profiles, EV and tonal corrections apply later to the enhanced source, so changing them never reruns RC Astro (R9.2 decision). The validity mask stays in AstroMosaic. Stored integer samples arrive in their stored units (0–65535 for 16-bit TIFF), so the map below always applies to them.
2. **Map the values** into [0, 1] with one affine map per panel: `x' = (x - lo) / (hi - lo)`.
   - `lo` is the smaller of 0 and the minimum valid sample.
   - `hi` is the larger of 1 and the maximum valid sample.
   - Invalid samples are set to the median of the valid ones, so they do not steer the network.
   - `lo` and `hi` are stored in the cache entry.

   Data already in [0, 1] passes unchanged, so the CLI never rescales or clamps.
3. **Write** a float32 FITS file with no ICC profile and `ROWORDER = 'TOP-DOWN'` to a temporary folder beside the cache. Read the output's `ROWORDER` back rather than assuming it.
4. **Run** the products in order, each on the previous output.
5. **Read and invert:** `x = x' * (hi - lo) + lo`. Restore the original sample values on invalid pixels. Samples the network changed stay as float32. AstroMosaic does not re-clip the result to the original range, because both products can legitimately move values.
6. **Check** that the dimensions, channel count and finite values match. Otherwise the run fails and no cache entry is written.

The photo profile decides which products are allowed:

- **BXT** needs linear data. It is enabled only for panels whose decoded samples are linear: linear projects, and photo panels with a linear assignment such as `linear-srgb`.
- **NXT** accepts linear and stretched data and is allowed for every panel.

The Enhance tab shows why BXT is unavailable for the selected panels.

## 5. Sky and ground

BXT is trained on sky images. On terrain it can sharpen edges or add halos, so its result is blended with the original inside AstroMosaic. NXT applies to the whole frame.

- **Sky + Ground and sky-only panels:** `out = m · bxt + (1 − m) · before_bxt`, where `m` is 1 minus the panel's ground mask smoothed with a Gaussian of σ = 8 source pixels (R9.2). The composition's α is in output pixels (σ 1.5) and too narrow for the coarse mask cells, so the blend uses its own source-pixel width. The blend runs in the mapped [0, 1] domain between the BXT and NXT runs. The mask fingerprint is part of the cache key, so editing the mask rebuilds the entry.
- **Panels without a mask** (Simple mode) use BXT on the whole frame.
- **Ground-only panels** (S5 separate ground frames) never get BXT.

## 6. Enhancement cache

- **Location and size.** A per-user folder beside the decode cache (`enhancement/`), with its own size limit (default 20 GB, configurable) and least-recently-used eviction like `io/decode_cache.py`. One 7362 × 4920 RGB panel at float32 is about 435 MB, so `panaroma1` (23 panels) needs about 10 GB.
- **Entry key.** SHA-256 of:
  - the source fingerprint (path name, size, modification time, as in `alignment_sources_key`)
  - the decode settings string
  - the sky-mask fingerprint (when BXT runs sky only)
  - the enabled products and their settings in a canonical order
  - `cliVersion` and each product's `mlVersion`
  - the adapter's own version tag (`rc-astro-enhance-v1`)
- **Entry content.** `pixels.npy` (float32) and `valid.npy` (the source validity), both memory-mapped, plus `entry.json`: key inputs, `lo` and `hi`, products, versions, timings and CLI warnings. It never stores license messages, which name the machine and user. `EnhancedPanelSource` serves the entry as a raw source and adds `rc-astro:<key>` to `mask_provenance`, so every decode-cache key derived from it differs from the plain source's, also behind a sky or ground selection.
- **Build.** The entry is built in `<key>.<id>.part/` and renamed when complete, like the decode cache.
- **Atomic writes.** A cancelled or failed run deletes its `.part` folder, including the temporary TIFFs. Entries are rebuildable and never hold the only copy of anything.
- **Decode cache.** The entry key reaches the decode-cache settings through `mask_provenance` (not `content_key`, which a sky or ground selection replaces), so pyramid levels built from enhanced pixels never mix with plain ones.

## 7. Staleness and missing entries

- **Alignment.** `alignment_sources_key` adds one line per enhanced panel: a token of the settings and of the CLI and model versions the project recorded at its last build (R9.3). Turning enhancement on or off, changing its settings, or rebuilding with a new CLI or model version therefore makes the saved alignment stale. The guided flow then offers Align again, as for any changed source.  - The key never starts the CLI. The `enhancement` block records `cliVersion` and each product's `mlVersion` when entries are built, and entry keys come from those recorded versions. A project opened on a computer without RC Astro keeps its key and alignment.
  - Panels that are not enhanced add nothing, so projects without enhancement keep their saved alignments.
  - Mask edits do not enter the alignment token. They change the entry key, so they rebuild the entry.
- **Which readers use the entry (R9.3).** The sky and ground render paths (preview, GPU scene, export, gap fill) and Align star detection and anchoring read the entry through `open_panel(..., enhancement=...)`, which wraps the raw reader before any sky or ground selection. Plate solving, inspection, band discovery, the sRGB check, mask proposal and editing, ground feature matching, thumbnails and control points read the plain file. Masks are drawn on plain pixels, which also keeps enhanced frames out of mask samples.
- **Products per panel.** BXT is dropped for panels whose samples are not linear and for ground-only panels. The entry key uses the remaining products.
- **Missing entry and CLI available.** Export and `mosaic` build it first, with progress (R9.4). The preview does not start a run of about a minute per panel: it shows the plain panel with the *Missing* badge, and the user runs Enhance Panels.
- **Missing entry and CLI unavailable or unlicensed** (for example, the project was opened on another machine):
  - Preview falls back to the plain panel and shows a *Missing* badge with a warning.
  - Export refuses, naming the panels and the reason. It does not silently export without enhancement ([AGENTS.md §6](../../../AGENTS.md#6-resources-and-reliability)).
  - The user either installs or activates the CLI, or turns enhancement off.
- **Exit code 77** stops the run with the activation message and the account URL. Entries already built stay valid.

## 8. Testing

- **Fake CLI.** A test executable (`tests/fixtures/fake_rc_astro.py`, run through the venv Python) prints the products and parameter documents of schema 6, streams the documented NDJSON, and applies a known transform (for example, a fixed 3 × 3 blur for "bxt" and a scale for "nxt"). It can be switched to exit with 77, emit an `error` event, hang until cancelled, or return a schema of 2. CI never needs RC Astro.
- **Unit and numerical tests.**
  - Detection order and parsing of the products document.
  - The schema gate for `--host`.
  - Event-to-progress mapping, and exit codes 77, 1 and 100.
  - Cancellation leaves no files.
  - The affine value map round-trips a synthetic panel with negative and above-one values within float32 precision, and invalid pixels come back unchanged.
  - The BXT sky blend follows the mask, and ground-only panels are untouched.
  - Every cache-key input changes the key.
  - A manifest 20 project loads with enhancement off, and version 21 round-trips.
  - The alignment becomes stale when enhancement changes.
  - Export refuses with a missing entry and no CLI.
- **Integration tests.** Marked to run only when a real `rc-astro` is found, and skipped otherwise. One small crop goes through BXT and NXT and checks the dimensions, finiteness and the recorded versions.

## 9. Acceptance

Run from source on the owner workstation with the real CLI:

1. **`pano16`** (prepared linear TIFFs, not the already denoised `pano16-denoise`), with BXT correct-only (sky only) and NXT at the defaults:
   - All five panels are enhanced, and the time per full panel is recorded. The 20 s per product estimate did not hold: BXT took 36–40 s and NXT 16–20 s on one panel (R9.2). The time is reported, not gating.
   - Align places 5 of 5 with no fewer star links than plain `pano16`, and link P95 is no worse than plain `pano16` plus 0.1 px.
   - The background noise of the sky export, measured as the robust sigma in fixed sky boxes, is at least 30 % lower than plain `pano16`.
   - Star FWHM in the corners is not larger than plain `pano16`.
   - The ground in the composition export shows no BXT halos, checked by the owner.
2. **Second run.** The project opens again with all cache hits and no CLI runs.
3. **Changes.** Changing a setting or the sky mask rebuilds only the affected entries. A setting change makes the alignment stale; a sky mask edit does not, the same as for plain panels (owner decision 2026-12-19, Q-072 item 7).
4. **No CLI.** With the CLI renamed away, preview shows the plain panels with the warning, and export refuses with the named reason.
5. **Same output from CLI and desktop.** The CLI `project enhance` followed by `mosaic` gives the same export as the desktop flow. Both must use the same Align options: the desktop takes the ASTAP catalog from Plate Solve Settings, the CLI from `--astap-catalog`.
6. **Cancellation** during a full-panel run leaves no partial entry or temporary file.
7. **Packaged beta.** The Windows build finds the installed CLI and repeats check 1 on `pano16`, at least for one product.

## 10. Effect on other work

- **Manifest version 21.** CLI JSON schemas list the new `enhancement` block.
- **Mask training samples.** Enhanced frames are excluded from the planned sky-mask sample collection ([SG later note](../../core_base_update.md#sg--sky-and-ground-layers-s1s5)), because RC Astro's license forbids using its outputs to train models. Samples come from plain panels, and the sample record notes whether the source was externally processed.
- **Distribution.** No RC Astro file is shipped or downloaded by AstroMosaic. [Q-005](../../../questions_open_topics.md#q-005---application-licensing-and-distribution-model) is unaffected. `THIRD_PARTY_NOTICES.md` and the release notes name RC Astro as an optional, separately licensed external tool.
- **Later back ends.** A GraXpert back end (GPL-3 code, CC BY-NC-SA 4.0 models) could use the same adapter interface. It is not planned.

## 11. Delivery steps

Following the lead and coder workflow:

| Step | Content | Owner |
|---|---|---|
| R9.1 | Adapter, fake CLI, adapter tests | lead (interface), agy (tests) |
| R9.2 | Value mapping, sky blend, cache entry, numerical tests | lead |
| R9.3 | Manifest 21, settings, staleness keys, decode-cache integration | lead |
| R9.4 | CLI commands and export reporting | agy |
| R9.5 | Preferences page, Enhance Panels dialog, panel badges | agy |
| R9.6 | Real-data acceptance on `pano16`, packaged beta | lead |
