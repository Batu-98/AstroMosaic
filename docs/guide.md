# AstroMosaic Guide

AstroMosaic assembles calibrated, integrated, linear astrophotography panels into mosaics.

[Desktop quick start](#run-the-desktop-app) · [CLI quick start](#run-the-headless-cli) · [Develop and verify](#develop-and-verify) · [Project documentation](#project-documentation) · [README](../README.md)

## Features

- Import monochrome FITS, as well as mono and RGB linear TIFF and uncompressed XISF. Export mono and RGB in all three. Sky exports store float32 samples, world coordinate system (WCS) metadata, and coverage in one file. [FITS and TIFF workflow](adr/0006-dual-fits-and-tiff-workflow.md) · [XISF interchange](phase-5a.md)
- Import camera RAW files (NEF, ARW, CR2, CR3, DNG, RAF, ORF, RW2, PEF) as linear RGB panels. [Camera RAW panels](#camera-raw-panels)
- Reuse validated WCS or plate solve offline with local ASTAP or Gaia catalogs. Refine relative alignment and brightness for mono panels.
- Build sky mosaics on a TAN or ZEA grid and preview or export individual filter bands on the same grid.
- Build nightscape mosaics in **Sky + Ground** mode: automatic sky masks, star links for the sky, ground links for the foreground, and one composition with a sky and a ground layer. [Sky and ground layers](core_base_update.md#sg--sky-and-ground-layers-s1s5)
- A guided flow from **Add Panels** to export, and the same flow in one CLI command (`astromosaic mosaic <project>`). [Guided workflow](core_base_update.md#r6a--guided-workflow)
- Blend the light of H-alpha frames into the red of a photo with an adjustable strength. [H-alpha frames](#h-alpha-frames-in-the-red-channel)
- Manual control points recover a panel that Align leaves unlinked, and lens groups decide which panels share a lens. [Control points and lens groups](#control-points-and-lens-groups)
- Save projects and relink moved panels. Edit sky masks and preview or export the sky, ground or composition layer.

## Quick Start

AstroMosaic is in beta. Windows 11 x64 is the tested platform. Run these source setup commands from the repository root in PowerShell with CPython 3.13 and Poetry 2.5 installed. Portable Windows distribution awaits redistribution review and clean-machine validation. [Release process](windows-release.md)

The portable Windows ZIPs are not code-signed yet. On Windows 11 with Smart App Control turned on, Windows blocks the unsigned launchers and offers no per-app exception, so the ZIPs run only where Smart App Control is off. On other PCs, SmartScreen may show "Windows protected your PC"; choose **More info › Run anyway** after checking the ZIP against `SHA256SUMS.txt`. Signed builds are tracked in [Q-065](../questions_open_topics.md#q-065---smart-app-control-blocks-the-unsigned-windows-launchers).

### Run the Desktop App

```powershell
poetry env use 3.13
poetry sync --only main -E desktop
poetry run python -m astromosaic.ui
```

#### Nightscape flow in five actions

1. **Add Panels** (or drop the files on the window). AstroMosaic checks each panel for ground, switches to **Sky + Ground** when it finds some, estimates the sky masks and plate solves the sky panels whose focal length and pixel size are known. With the built-in star catalog, sky panels 8° and wider skip that solve and are placed on the sky at Align from their star patterns. If optics, or the ASTAP setup for narrower panels, are missing, one dialog asks for them per camera.
2. **Align** (highlighted when it is the next step). It links the sky panels by their stars and the ground panels by shared features, then opens **Preview** on the **Composition** layer. With the built-in star catalog, Align also checks the focal length: a wrong value (up to about 2.2 times too long or too short) is corrected for that alignment, and the summary names the value it used; the project keeps yours. A wide sky panel that shares too few stars with the others is placed by its own star pattern or saved plate solve. When the first Align finds panels panned along a horizon row, the grid switches from TAN to **MER** so the horizon stays level; a vertical panorama keeps TAN, and a projection you choose afterwards is kept.
3. Adjust the look in the preview side panel: projection, exposure and brightness, and the ground offset and EV. The preview refreshes by itself.
4. **Export**, then **Export** in the dialog after choosing the format and path.

The panel table's **Status** column names each panel's next step. Use **Edit Sky Mask** from the panel's context menu when a horizon needs correction. Camera TIFFs without a brightness unit tag need a photo profile first (**Mosaic Settings → Photo**, or `project set-photo --photo-profile linear-srgb`).

#### Camera RAW panels

Add camera RAW files as they come from the camera; there is no need to convert them to TIFF first. **Add Panels**, drag and drop and `project create` accept `.nef`, `.arw`, `.cr2`, `.cr3`, `.dng`, `.raf`, `.orf`, `.rw2` and `.pef`, also mixed with TIFF panels. The files stay unchanged and the project refers to them directly. [Design](superpowers/specs/2026-12-23-raw-import-design.md) · [ADR-0045](adr/0045-camera-raw-import.md)

- **Development.** The first preview or Align develops each file once into linear color without sharpening, noise reduction or automatic brightening. Later steps read the stored result.
- **Tested cameras.** Results were checked with the Nikon D5300 and the Sony A7R. Other models show *not tested* in the panel details; compare the colors of the first mosaic with a developed photo. Monochrome, four-color and already demosaiced files are refused with the reason.
- **Color.** RAW panels are linear and need no photo profile. Their profile field shows *Camera RAW (linear)*, and the project profile applies only to the other panels.
- **White balance.** RAW panels use the camera's daylight white balance. **Mosaic Settings → Photo → RAW white balance** can use the as-shot values of one panel for all RAW panels of the same camera model instead. In the CLI, use `project set-photo <project> -o <copy> --raw-white-balance as-shot:2`, or `daylight` to go back. The alignment stays valid after a change; RC Astro results of RAW panels have to be made again. Projects with an as-shot choice need AstroMosaic 0.5 or later (manifest version 22).
- **Disk space.** The developed panels are in the per-user decode cache: about 0.25 GB per 24-megapixel file and 0.37 GB per 36-megapixel file, preview levels included. The cache holds up to 20 GiB and removes the least recently used entries. Set the environment variable `ASTROMOSAIC_DECODE_CACHE_GIB` to change the limit. Deleting the cache is safe; the files are developed again.

#### Preview while it is rebuilt

The preview keeps its picture while a new one is prepared. The title above it says what you see:

- *Updating*: the picture already shows the new position, for example after turning the sky. You can zoom, pan and turn it again.
- *Updating, previous settings shown*: the picture belongs to the settings before your last change.
- *Outdated*: no new preview is running. Refresh the preview to see the current settings.

Corrected masks, gap fits, edge settings, brightness solutions and the ground tone are saved and used again, also after closing the program and in exports. They are in the folder `steps` beside the decode cache and take at most 1 GiB. Deleting the folder is safe; the results are computed again. The environment variable `ASTROMOSAIC_STEP_STORE` selects another folder, or `off` to compute everything each time.

The desktop prepares previews in a second process, so Task Manager shows AstroMosaic twice. If that process ends, AstroMosaic starts a new one and repeats the preview. If that fails as well, previews run in the window until you restart the program, and the status line says so. Set `ASTROMOSAIC_PREVIEW_WORKER` to `off` to always work that way.

Align uses more processes while it runs, up to one for each processor core and at most eight. It keeps the stars and ground features of each panel, so a second Align measures only panels whose file, mask or enhancement changed.

#### Control points and lens groups

When Align leaves a sky panel unlinked or a ground panel *Ground unplaced*, select the panel and choose **More → Control Points…**. Pick the neighboring panel and the layer, then click the same star (sky) or the same ground feature in the left and the right view. Two or three sky pairs spread across the overlap are enough; ground needs at least three. The wheel zooms and a right-drag pans. Run **Align** again: the pair is linked from the points, and the Align report marks it *manual*. A point that disagrees with the others rejects the pair instead of distorting the mosaic. An automatic link always wins over control points. [Design](superpowers/specs/2026-12-09-r6b-control-points-design.md)

**More → Lens Groups…** names each panel's lens group. Panels with the same name link as one lens; an empty name keeps the automatic grouping by image size and focal length. Landscape and portrait frames of one lens belong to the same group. Use it when two lenses share a sensor size and similar EXIF focal lengths, or when one lens reports different focal lengths.

Both editors create one undoable project edit, saved in the project (manifest version 19).

#### Enhance panels with RC Astro (optional)

RC Astro's BlurXTerminator (BXT) and NoiseXTerminator (NXT) are separate commercial products. AstroMosaic does not include or download them. If you have installed and licensed the RC Astro command-line tool, AstroMosaic can run it on your panels before Align. Your original files stay unchanged: the results are cached copies that Align, the preview and the export then use. [Design](adr/0044-external-rc-astro-enhancement.md)

1. Open the **Enhance** tab beside **Panel** in the inspector and turn on the **RC Astro** switch. The settings icon beside it sets the path of the tool and the compute device.
2. Select panels in the table and turn **Use enhanced version** on or off for them.
3. Set the strengths. BXT starts with sharpening strengths of 0.25 on the sky only (turn on **Correct only** to fix star shapes without sharpening); NXT starts with denoise 0.6 and a separate color strength of 0.9.
4. Choose **Run all**, or **Run selected** for the selected panels. The tab shows each selection's state and the estimated cache size, and the console lists the steps, warnings and errors.
5. Run **Align** again: a change of the enhancement settings makes a saved alignment out of date.

BXT needs linear data, so it is skipped for stretched panels and for ground-only panels, and the tab says why; NXT still runs on them. To export on a computer without RC Astro, turn the switch off.

For a sky preview, use **Add Panels** and **Plate Solve** in **Panels**, then switch to **Preview** and choose **Build Preview**. The preview area shows the next step while it is empty. **Auto Frame** starts on in a new desktop project. Use **Use Preview Grid** to adopt a fitted sky grid for export, or set a grid in **Mosaic Settings**. Use the layer selector for sky, composition or ground in **Sky + Ground** mode. [Sky workflow](phase-3c.md#desktop-workflow)

Enter decimal values in desktop settings and panel cells using your system decimal separator, such as `1,5` in Turkish or `1.5` in English. Leave out digit grouping separators. The desktop crop field still uses commas between its four integer coordinates. CLI arguments and project files use a decimal point.

**Settings → GPU Acceleration** lets you switch preview acceleration on or off. It starts on and remembers your choice. The same dialog sets how much of the graphics card's dedicated memory the preview may fill with image pages: 90 % by default, from 10 % to 95 %. When the pages reach this limit, the least recently shown ones are released and the view draws from coarser levels; exports are not affected. **Also draw large Sky + Ground photo exports on the GPU** is off at first. It applies to *Composition* and *Ground* photos from 50 megapixels and is more than twice as fast on the measured PC. Color and brightness stay the same on average. From pixel to pixel the noise differs slightly from a CPU export, by more than one 8-bit step in about 1 % of the pixels with the default stretch, and single pixels at the edge between sky and ground can differ strongly. The CPU takes over when the GPU fails or its picture does not match, and the command panel tells which one drew the picture. If the driver does not report its memory, the limit is 1 GiB. AstroMosaic uses CPU sampling automatically when hardware OpenGL compute is unavailable. [Preview settings](phase-3c.md#desktop-workflow)

Use **Resolution Scale** in the preview toolbar to choose **25%**, **50%**, **75%**, or **100%** of the normal overview resolution. The default is **50%**. [Preview geometry](phase-3c.md#geometry-and-display)

The actual zoom percentage measures device pixels per output pixel. **Fit View** shows the full grid and **1:1** shows one output pixel per device pixel around the current view center. The preview reports when native samples are visible alongside or in place of overview samples.

The panel control table opens in **Overview**. Choose **Optics**, **Files**, or **All properties** to compare additional columns. Use **Tab** and **Shift+Tab** to leave the table and the arrow keys to move between cells. Press **F2** or double-click to edit a weight, band, focal length, or pixel size. Press **Space** on the **Sky** checkbox to toggle inclusion in the sky layer. The desktop starts in dark mode. Choose **View → Theme** to switch between dark and light appearances. [Panel controls](phase-3b.md#panel-control-table)

**Overview** places the WCS and solve result together before the optics columns. Section headings and the job percentage scale with the system text size.

The desktop uses the system text size. Panel rows grow when the system font needs more space. The panel name stays visible during horizontal scrolling. Combine the filename, sky band and WCS filters to narrow the table. **Clear Filters** restores all rows. The Plate Solve summary shows reuse, new solutions, failures and unprocessed panels. Resolve a displayed prerequisite such as a missing sky mask, or select the panel and open **Plate Solve Details** to inspect its attempts.

Enable **Panel Outlines** on a sky preview to see projected detector boundaries. Selecting inside an outline highlights the corresponding panel. **Show in Panels** reveals the selected row, and **Clear Filters** reveals rows hidden by the current filters. The outlines describe detector geometry. The mosaic coverage display shows valid samples and mask holes.

Desktop export opens one dialog with the effective grid, dimensions, format, alpha choice and destination path. It exports what the preview shows. Explicit command-line and session export paths write through the same export jobs. **Settings → Partitioned CPU Export** is off at first. When it is on, an export from 24 megapixels that the CPU draws runs in four processes on the performance cores of the processor. The picture is the same, and it uses more memory. It stays in one process when each would get fewer than three threads.

The desktop opens on **Panels** and restores its last window bounds and Command Panel arrangement. The first launch opens maximized. Choose **View → Reset Workspace** for the default layout. Use the left menu or its Up and Down keys to switch between **Panels** and **Preview**. Tab from the menu returns to the last available control in the selected view. Select **View → Preview Focus Mode** or press **Ctrl+Shift+F** from Preview to hide the Command Panel. Exit the mode from the same menu, the shortcut, or **Exit Focus Mode**.

An empty workspace offers **Open Project** and **Add Panels**. Open a recent project from the Panels list or **File → Recent Projects**. The File menu also lets you remove unavailable entries or clear the list. Drop one `.astromosaic` project to open it or drop a group of FITS, TIFF, XISF or camera RAW panels to add them as one undoable edit.

The status area follows the current job in either view. Use **Expand Command Panel** to read the transcript or enter a command. Collapse it to recover workspace height. **Tools → Command Panel** shows or hides the panel controls. **Cancel Job** is available in the shared status area during work, including when the transcript is hidden.

Two lines mark the selected panel row. Dashed borders mark unavailable buttons and selectors.

Choose the projection in the preview side panel. After a preview, the line below the cards gives the size of the sky and suggests a projection; a dot marks its card. [Names and rules](projection-report.md#46-make-the-choice-easier) With a fixed grid, a projection change keeps the center and scale by default. When a part of the picture is then outside the grid, the panel says how much and offers **Fit Size**. It changes the size and the crop, sets a shift back to zero, and keeps the center, rotation and pixel scale. Check the size in the note first: a wide field in STG or TAN can need a very large grid. [Sky projection](phase-5b.md)

Choose an available **Sky band** for a band-specific preview and export. Panels without a filter label or declared common filter use the `Unspecified` band. Assign a known label with **Panel Settings → Sky band override**. [Per-band workflow](phase-5c.md)

Choose **XISF mosaic** in the export dialog for a single file containing linear samples and coverage. **Add Panels** can reopen the exported sky image or another supported uncompressed XISF file. [XISF interchange](phase-5a.md)

For a mixed panel, right-click its row and choose **Auto Sky Mask** or **Edit Sky Mask**. Select the sky and apply the mask. The remaining valid area becomes foreground. The **Sky mask** column shows the panel's current mask status. **Panel → Renew Automatic Masks** estimates the automatic masks of the whole project again, for example after an update; masks you edited or attached and panels you set to Sky stay. Run **Align** afterwards to place the ground again. [Mixed-panel workflow](phase-3d.md#desktop-workflow)

Use **Tools → Plate Solve Settings** to choose and check the local ASTAP CLI and Gaia paths. For an ASTAP installation, select `astap_cli.exe` and the folder containing its catalog tiles. You can also choose the folder of the wide-field star catalog used by **Align** for panels 8° and wider, or leave it empty to use the built-in catalog. **Check Paths** verifies the catalog checksums and reports the version and folder that **Align** uses. Fresh ASTAP settings use **Automatic**. Set the per-panel, per-attempt and optional batch limits there. Select **Plate Solve** and save the project to retain the results. **Panel → Plate Solve Details** shows effective hints, the catalog, the result of each attempt and measured regional errors when available. **Panel → Revalidate Plate Solution** requests a fresh catalog fit. [Desktop plate solving](phase-3b.md#desktop-plate-solving) · [Masked solve results](phase-6.md#local-masked-solve-results)

The **Command Panel** opens at startup and records summaries of desktop operations alongside CLI output. Use **Tools → Command Panel** to toggle it. On short windows, the output area can shrink to two lines while the command entry stays visible. Select the working folder field to copy its full path. The panel runs commands such as `project validate` and `project export` and supports render progress, cancellation and session history. [Command panel workflow](phase-4c.md#desktop-workflow)

Use **Edit → Undo** with **Ctrl+Z** and **Redo** with **Ctrl+Y** or **Ctrl+Shift+Z**. The Sky Mask and Control Points editors use the same shortcuts for their drafts. Applying a draft creates one project edit. Save keeps the history for the open session. New, Open and Close clear it. Each history keeps up to 100 steps or 8 MiB of project or draft values and drops the oldest steps first. [Desktop edit history](phase-9.md)

Build a visual sky preview from camera RAW files or RGB UInt16 TIFFs with supported profiles to enable **Export Photo Mosaic**. Use the **Photo** tab in **Mosaic Settings** for profile, exposure and brightness choices, and **Panel Settings → Photo** for per-panel profile or EV overrides. A photo preview opens in **Preserve Tone**, or in **Use Preview Tone** when the unstretched image would look nearly black, as linear data tagged sRGB does; your own choice then holds until you open another project. For such linear exports, assign **linear sRGB** in the Photo tab for correct tone. Choose **Preserve Tone** or **Use Preview Tone** for the tone of the exported picture at the full preview grid resolution. [Photo workflow and CLI](phase-8.md#8c-photo-color-and-exposure-workflow)

Color controls for photos work on the finished panorama and never on single panels. Linear FITS data and scientific exports do not change.

- **Auto color** (*Light & Color*) sets the color from the stars of the panorama, whose true colors the star catalog knows. It needs panels that **Align** placed on the star catalog and *Standard* brightness. When it cannot measure, the picture keeps its color and the line below the switch gives the reason. It is on in new projects; a project saved before this version keeps its color until you turn it on.
- **Temperature** and **Tint** change the photo at once, on top of *Auto color* or without it. Black and white stay neutral. **Reset color** sets both back to 0.
- **Neutral shadows** (*Display & Stretch*) fades the color of areas far darker than the sky, where it is mostly noise. Like *Stretch* it belongs to the view and is not saved. It is on when the window opens. Turn it off when dark ground should keep its color.

In the CLI, `project set-photo <project> -o <copy> --auto-color --temperature 20 --tint -5` saves the settings, and photo exports use them. Photo exports also use *Neutral shadows*, like the window; `--no-neutral-shadows` turns it off. Projects with *Auto color*, a temperature or a tint need the next version after 0.5.0b10 (manifest version 23).

#### H-alpha frames in the red channel

A mosaic can take the light of H-alpha frames into its red. The color panels must make a photo, and the H-alpha frames need three channels and a photo profile, for example camera RAW files or stacks taken through an H-alpha or an H-alpha and O III filter, with the lens of the color frames. Mono H-alpha frames are not supported yet.

1. Add the H-alpha frames beside the color panels. Select each one and turn on **H-alpha** in the panel inspector. *Looks like an H-alpha frame* appears when the file or filter name says so; the program never marks a panel by itself.
2. Run **Align**. The marked panels are aligned like the others, also when the camera was turned between landscape and portrait. They add nothing to the color picture, the ground, the brightness match or *Auto color*. A marked panel that shows trees or ground needs a sky mask: **Auto Sky Mask** makes one, and blurred trees at an edge may need **Edit Sky Mask**.
3. Build the preview and set the blend in the section **H-alpha** of the preview settings.

- **Strength** (0 to 100 %, at first 50) is the amount of light. At 0 the file is the same as without the H-alpha frames.
- **Noise threshold** (0 to 5) leaves out light that is fainter than this many times the noise. Raise it when empty sky turns red.
- **Star light** (-100 to 100 %) corrects how much starlight is taken off the H-alpha frames. Raise it when stars keep red halos, lower it when they show dark rings. It starts a new preview; the other two follow at once.
- **Show H-alpha only** shows the added light in gray. It is for viewing and never reaches a file.

Green, blue and the ground stay as they are. The light is made for pictures, not for measurements: a faint rest of starlight can stay in the brightest parts of the Milky Way. A panel that cannot be used is left out, and the *Role* column, the section and the messages give the reason. A photo saved as FITS holds the light in the extension `HALPHA`, and its linear data stay free of it. These projects use the CPU for the picture in the window and for exports. Marked and turned panels need manifest version 26, so older versions cannot open such a project. [ADR-0056](adr/0056-halpha-layer.md)

In the CLI, `project set-halpha <project> --panel 3 --strength 60 -o <copy>` marks a panel and sets the blend (`--remove`, `--threshold`, `--star-light`). `project validate` and `project export-photo` name the H-alpha panels and the ones left out.

#### Photo formats

Choose the photo format in the export window, or by the file suffix with `astromosaic project export-photo`:

| Format | Bit depth (default in bold) | Transparency | Use |
|---|---|---|---|
| TIFF | 8, **16**, 32-bit float | optional alpha channel | editing |
| PNG | 8, **16** | optional alpha channel | lossless sharing |
| JPEG | 8 | none, uncovered canvas is black | sharing; quality 1-100, 95 by default |
| FITS | 16, **32-bit float** | coverage extension | processing in PixInsight or Siril |

**Size** exports a smaller picture, from 5 to 100% of the side length. **Smooth downsizing** averages all source pixels under each output pixel. Turn it on for a smaller picture: without it, small stars become brighter or fainter by chance. It takes longer, and the CPU draws it even when GPU export is on. In the CLI use `--size PERCENT` and `--smooth` with `project export-photo`.

The FITS file holds the linear RGB image before the tone, its sky position, the coverage and the picture with the chosen tone (`DISPLAY`). A *Composition* also has the layer codes and the ground weight. It takes about three times the space of the TIFF. The CLI options are `--bit-depth`, `--quality` and `--no-alpha`. AstroMosaic itself reopens only the 16-bit TIFF. [Decision](adr/0052-photo-export-formats.md)

With **Live Sky Preview** enabled, an opened sky preview refreshes as its inputs change. Zoom for **1:1** detail and use **Edit Crop** to adjust the automatic bounds on the full grid. **Apply Crop** saves the selected pixel rectangle in the project grid for the next export. [Framing locks and crop controls](phase-3c.md#adaptive-framing-and-interactive-crop)

In Mercator and Panini, **Auto Frame** crops the parts of the sky that are drawn larger than **Mosaic Settings → Largest stretch** times the scale at the center (3 by default; `--stretch-limit` in the CLI). The dashed **Export Frame** in the **Overlays** menu shows the edge and the size of the exported picture. Use **Crop** to see the parts that were left out and to bring them back.

**Straighten** turns the view of an aligned project from lines you draw along features that are upright or level in the scene: walls, posts, straight trunks, the sea horizon. A line counts as upright when it is nearer to a column than to a row. Mark two features in different directions; a single line cannot tell a tilted view from a leaning tree. The lines are saved in the project.

**Mosaic Settings → Shift (px)** moves the picture in the frame without tilting the view, so upright lines stay parallel. It needs **Auto Frame** off. In the CLI, `project set-view` saves a copy with `--yaw`, `--pitch`, `--roll`, `--shift-x`, `--shift-y`, or `--reset`.

Press **Tab** to focus a loaded mosaic preview, or click its image area. Use the arrow keys to pan, **+** or **=** to zoom in, **−** to zoom out, and **Home** to fit the view. **Tab** moves from the preview to **Fit View**. For exact crop coordinates with the keyboard, use **Mosaic Settings → Crop (x, y, width, height)**.

**Edit Crop** focuses the preview as soon as the full grid is ready. In this mode, the arrow keys move the rectangle one output pixel at a time, **Shift+arrows** adjust its right or bottom edge, and **Ctrl+arrows** pan the view. **Shift+Tab** reaches **Cancel**, **Apply Crop**, and **Use Auto Crop** in that order. Press **Space** to activate the focused button or **Esc** with the preview focused to discard the draft.

On import or project reopen, **Panel Settings** automatically fills the available focal length and X and Y pixel sizes and shows the camera model. The readers use FITS keywords, TIFF EXIF/XMP and FITS-style metadata, and XISF instrument properties and FITS keywords. Per-panel edits override the corresponding file values. [Supported optics and units](phase-3b.md#panel-wcs-and-plate-solve-hints)

### Run the Headless CLI

For a CLI-only setup, install the core dependencies. The desktop setup also includes the CLI.

```powershell
poetry env use 3.13
poetry sync --only main
```

Run `smoke` to verify a tiny FITS projection and its coverage. To work with your own panels, put them in `data/` and create `output/` for exports. Both directories are ignored by Git.

```powershell
poetry run astromosaic smoke
New-Item -ItemType Directory -Path output -Force
poetry run astromosaic inspect data/panel-a.fits
poetry run astromosaic mosaic data/panel-a.fits data/panel-b.fits -o output/mosaic.fits --center 359.999 20 --size 1500 900 --scale 2 --progress
```

`inspect` reports the available camera and telescope names, focal length, pixel pitch, and image scale. Use inputs with compatible channel layouts and brightness scales within each render or filter band.

Set `--center`, `--size`, and `--scale` for your field. The `mosaic` and `project create` commands default to TAN. Pass `--projection ZEA` for a zenithal equal-area sky grid. Choose `.fits` for FITS, `.tif`/`.tiff` for TIFF, or `.xisf` for uncompressed XISF. Run `astromosaic mosaic --help` for filter and brightness declarations, blend weights, crop and rotation, and resource limits. [ZEA workflow](phase-5b.md) · [TIFF contract](phase-3a.md#sample-and-metadata-contract) · [XISF contract](phase-5a.md#scope)

Use `astromosaic project create` to save a sky project that the desktop can reopen. Use `astromosaic project validate` to check the saved sky layer. Use `astromosaic project export` to render a saved sky, ground or composition layer. Project commands accept `--json` for scripts. Pass `--progress` to report export progress. [Project commands](phase-4a.md) · [Python and PowerShell batch examples](phase-4a.md#run-a-batch)

Use `project solve` to save a new project with its solved WCS attached. The preparation commands also relink moved inputs, set roles, masks, optics and the ground offset. In the desktop Command Panel, `session save "Night.astromosaic"` saves the active project directly and `session export -o "Sky.fits"` uses its current settings. [Headless preparation](phase-4a.md#prepare-a-project-without-the-desktop) · [Live session controls](phase-4c.md#control-the-active-project-without-dialogs)

Use `astromosaic project bands` to list a saved project's filter groups. Pass `--band FILTER` to `project validate` or `project export` to work with one band on the saved grid. Add a `band` to each job in a batch list to export several bands. [Per-band workflow](phase-5c.md)

Run the whole nightscape flow without the desktop:

```powershell
poetry run astromosaic project create data/pano/*.tif --mode sky-ground -o output/pano.astromosaic
poetry run astromosaic project set-optics output/pano.astromosaic --camera "ILCE-7M3" --focal 24 --pixel-size 5.94 -o output/pano-optics.astromosaic
poetry run astromosaic mosaic output/pano-optics.astromosaic -o output/pano.tif --progress
```

`mosaic <project>` estimates the masks, plate solves, aligns and exports the composition (or the sky, with the reason, when no ground is placed) and saves `<stem>.flow.astromosaic`. Recover an unlinked pair with `project set-control-points <project> --layer sky --panels 2 3 --point LX LY RX RY …` (repeat `--point` per pair in one call, zero-based source pixels; the call replaces saved points unless `--add` is given, and `--clear` removes them), name lens groups with `project set-lens-group --panel N --group NAME` (or `--auto`), and list both with `project control-points`.

With your own RC Astro command-line tool installed, check it with `tools rc-astro`, then set and build the enhanced copies. `project export` and `mosaic` build missing copies first:

```powershell
poetry run astromosaic tools rc-astro
poetry run astromosaic project set-enhancement output/pano.astromosaic --bxt --nxt --denoise 0.6 -o output/pano-rc.astromosaic
poetry run astromosaic project enhance output/pano-rc.astromosaic -o output/pano-enhanced.astromosaic --progress
```

Use `solve` to reuse a validated WCS or try the configured local ASTAP CLI followed by Gaia. New solutions must pass catalog match and RMS checks within the default 120-second panel budget. Install the catalogs and the ASTAP CLI separately. [Offline solver setup](phase-2.md#offline-solvers) · [Plate solve validation](phase-36-results.md)

This example uses a local Gaia catalog with approximate pointing and scale. Use the saved sidecar for the matching input panel and add `--refine` to fit relative shifts, stellar gains, and a background offset. Add `--background plane` to evaluate a plane. Pass any supplied sky mask to both commands.

```powershell
poetry install -E gaia
poetry run astromosaic solve data/panel-a.fits --gaia-catalog catalogs/gaia/stars-gaia.bin --hint 359.999 20 --scale 2 -o output/panel-a.wcs.json
poetry run astromosaic mosaic data/panel-a.fits data/panel-b.fits --wcs 1=output/panel-a.wcs.json -o output/refined.fits --center 359.999 20 --size 1500 900 --scale 2 --refine --progress
```

## Develop and Verify

```powershell
poetry sync -E desktop
poetry check --lock
poetry run pytest
poetry run python -m astromosaic smoke --spawn
poetry run ruff check src tests
poetry run mypy
poetry run python -m astromosaic.ui.viewport_probe --backend gpu
poetry run python -m astromosaic.ui.viewport_probe --backend cpu
```

The viewport command checks a small projection and exits. The [Phase 0 evidence](phase-0.md) includes build commands for both local bundles and a reproducible offline ASTAP trial. Update [development progress](../progression.md) and [open topics](../questions_open_topics.md) after meaningful changes.

## Project Documentation

| Document | Purpose |
| --- | --- |
| [AGENTS.md](../AGENTS.md) | Mandatory working rules for development agents. |
| [progression.md](../progression.md) | Current phase, concise work history, verification, and next action. |
| [questions_open_topics.md](../questions_open_topics.md) | Open decisions, problems, risks, and their resolutions. |
| [Python-first architecture](../astro_mosaic_python_first_architecture_en.md) | Active technical plan, revision 3.12, covering desktop workflows, astronomy validation, automation, formats, and [Phase 7 terrain panorama registration](../astro_mosaic_python_first_architecture_en.md#105-phase-7-delivery-stages). |
| [Application workflow reference](workflows.md) | Current desktop, CLI and batch flowcharts, including data validation, failure, cancellation and retry. |
| [Phase 0 evidence](phase-0.md) | Platform matrix, fixture tolerances, probe results, and packaging procedure. |
| [Phase 1 FITS reference](phase-1.md) | CLI contract, fixtures, export checks, and measured resource use. |
| [Phase 2 astronomy reference](phase-2.md) | Offline catalog setup, WCS sidecars, masks, refinement, and acceptance evidence. |
| [Phase 3A linear TIFF](phase-3a.md) | Sample formats, WCS and coverage layout, interoperability limits, and Windows fixtures. |
| [Phase 3B projects and jobs](phase-3b.md) | Desktop setup, project save and relinking, worker progress, and cancellation. |
| [Phase 3C sky preview and export](phase-3c.md) | Preview controls, display backends, and comparison against reopened exports. |
| [Phase 3D sky masks](phase-3d.md) | Foreground tags, editable masks, and sky-only processing. |
| [Phase 3E foreground and composition](phase-3e.md) | Independent layers, shared horizon placement, seam controls, and layer exports. |
| [Phase 3F Windows package](phase-3f.md) | Reproducible package build, background acceptance checks, and clean-machine follow-up. |
| [Application test guide](application-tests.md) | Agent instructions and reproducible sky-only, wide-field, skewed and foreground fixture pairs. |
| [Phase 3.6 plan](phase-36.md) | ASTAP priority, automatic catalogs, match/RMS evidence, scale recovery, SIP/edge validation and total solve budgets. |
| [Phase 3.6 results](phase-36-results.md) | Windows plate-solving evidence, supported catalog modes and remaining checks. |
| [Phase 3.6A evidence](phase-36a.md) | Native capabilities, frozen contracts, TIFF EXIF/XMP import and the reference experiments. |
| [Phase 4B large mosaics](phase-4b.md) | Reproducible 12-panel benchmarks, memory measurements and independent FITS/TIFF checks. |
| [Phase 5A XISF interchange](phase-5a.md) | Linear XISF inputs, exports, supported metadata, and verification. |
| [Phase 5B sky projection](phase-5b.md) | Equal-area ZEA grids, saved settings, and wide-field geometry checks. |
| [Phase 5C per-band output](phase-5c.md) | Saved sky band assignments, individual previews and exports, and batch jobs. |
| [Phase 6 real-observation reliability](phase-6.md) | Reference data, foreground pairing, masked solving, ZEA previews, and Windows lifecycle and release acceptance. |
| [Phase 7 terrain panorama registration](phase-7.md) | Panorama research, manual and automatic terrain points, camera geometry, and real-data Windows acceptance. |
| [Phase 8 color, photometry and optics](phase-8.md) | Photo export, input profiles, matrix color conversion, linked exposure and brightness. Later stages cover advanced fits and optics. |
| [Phase 9 desktop undo and redo](phase-9.md) | Planned project and editor history, saved-state behavior, worker results and Windows acceptance. |
| [ADR-0001](adr/0001-python-first-baseline.md) | Records which architecture is active and which decisions remain unverified. |

All project Markdown, source comments, identifiers, logs, and default application text are written in English.
