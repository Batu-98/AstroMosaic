# Stack exposures before the mosaic

**Status: approved by the owner on 2026-12-27.** The owner chose the approach (one stack per direction, before the mosaic) and approved the design the same day. Coding has not started; the owner asked to wait with it. Tracked in [Q-080](../../../questions_open_topics.md#q-080---stacking-support). No product code exists yet. The numbers come from throwaway trials on the owner's frames.

## 1. Intent

A nightscape photographer takes many exposures of each direction, because one exposure is noisy. Today they stack them in another program and add the result to AstroMosaic. AstroMosaic would do this itself: camera RAW frames of one direction go in, with optional dark, flat and bias frames, and one clean linear picture comes out. The mosaic uses it like a single RAW frame.

**What the owner asked for (2026-12-27)**

- Sigma rejection as the default method.
- A speed goal with many frames.
- A light and accurate design.
- Support for dark, flat and bias frames.

**Goals**

- Remove satellites, aircraft and hot pixels without dimming stars, from 3 frames up. With 3 frames a faint rest of a bright trail can stay ([Section 4.6](#46-measured)).
- Keep the data linear and unclipped, so Align, color, H-alpha and export work as they do with a RAW panel.
- Say which frames were left out, and why.
- Add no new dependency, and stay within the memory limit of the project.
- Work in the desktop and the CLI.

**Non-goals for the first version**

- Untracked frames that need separate stacks for the sky and the ground.
- Drizzle, comets, mosaics of stacks inside one step, live stacking.
- Scaling a dark to another exposure time.
- FITS, TIFF or XISF input frames, and monochrome sensors.
- Weights by frame quality. A frame is used or left out.
- GPU processing.

**What would make this a failure:** stars that lose brightness, a nebula that is rejected as an outlier, a frame that is dropped without a word, or a stack that has a different color than its frames.

## 2. Approaches

| Approach | For | Against |
|---|---|---|
| **A. One stack per direction, before the mosaic (chosen)** | The rest of the program sees one panel. Each stack is computed once. The file can be kept and opened elsewhere. | Temporary disk space, 147 MB per 24 MP frame. |
| B. All frames as panels of the mosaic, with rejection while rendering | No intermediate file. | Each preview and export would read every frame. Align is not made for it: 12 frames were not done after 12 minutes. |
| C. Call an external stacker such as Siril | Least code. | Another installation, and no control over speed, color and result. |

## 3. What the user sees

*Stack exposures...* opens a dialog. The user adds light frames, or a folder, and may add dark, flat and bias frames. The program proposes groups:

```text
Stack exposures
  Lights   57 files                                   [Add...]
  Darks     7 files   60 s, ISO 3200                  [Add...]
  Flats    15 files                                   [Add...]
  Bias     15 files                                   [Add...]

  [x] Stack 1   16 frames   60 s  f/2.8  ISO 3200   Color    [Frames...]
  [x] Stack 2   20 frames   60 s  f/2.8  ISO 3200   Color    [Frames...]
  [x] Stack 3   10 frames   90 s  f/2    ISO 6400   H-alpha  [Frames...]
  [x] Stack 4    4 frames    8 s  f/2    ISO 6400   Color    [Frames...]

  Method  [Sigma rejection v]   Limit [3.0]
  Folder  D:\...\stacks                               [Change...]
                                        [Cancel]  [Stack]
```

- Groups come from the camera model, picture size, orientation, exposure time, aperture, ISO, and direction. Two frames have the same direction when their stars agree after a small shift and they share at least 80 % of the picture. Neighboring panels of a mosaic share stars too, but less of the picture. In the trial, 241 star pairs of one direction agreed on a shift, and 7 pairs of two directions. The user can move, split and join groups, and untick frames.
- **The program cannot see a filter in the file.** It never guesses *H-alpha*; the user marks the stack. Frames of one direction with and without the filter fall into separate groups only when their exposure settings differ. The dialog says this.
- While it runs, the dialog shows the step, the progress and *Cancel*.
- At the end it shows the frames used, the frames left out with the reason, the share of rejected samples and the noise against one frame. *Add to the project* adds each stack as a panel.

**CLI:** `astromosaic stack LIGHTS... [--dark PATH...] [--flat PATH...] [--bias PATH...] --output FILE [--method sigma|median|mean] [--limit 3.0] [--json]`. It makes one stack. `--list-groups` prints the proposed groups and stops.

## 4. How a stack is made

All steps before the demosaic work on the sensor mosaic. Files of the owner are only read.

### 4.1 Masters

| Master | How | Missing |
|---|---|---|
| Bias | Median of the frames | The camera's black level |
| Dark | Median of the frames; it contains the bias, so no bias is subtracted from the lights as well | The bias master, or the black level |
| Flat | Each flat minus the bias, scaled to the same level, then the median. Each of the four mosaic positions is smoothed on its own (sigma 3 samples) and set to 1 at the center of the picture | No flat correction |

- Dividing each color by its own center keeps the lamp's color out of the picture. The smoothing keeps the noise of few or dim flats out. It also softens the edges of dust shadows. The width is a value to check in acceptance.
- **Hot pixels** come from the dark: samples that stand out from it by more than 5 times its noise. They are replaced by the median of the four nearest samples of the same color. Without a dark, the rejection has to remove them, which works only if the frames shift against each other. The report says so.
- **Checks:** camera model, picture size and ISO must agree. A dark also needs the exposure time of the lights within 5 %. For a flat, the focal length and aperture must agree if the file has them. A mismatch is a warning that names both values, and that master is not used unless the user chooses *Use anyway* (`--force-calibration`). A different size or camera cannot be forced.
- Masters are kept in the cache under the fingerprints of their files.

### 4.2 Light frames

1. Read the mosaic. Mark the saturated samples now, because the flat correction would hide them.
2. Subtract the dark (or bias, or black level) and divide by the flat. Negative values stay.
3. Store the result as 16 bit for LibRaw, with the black level added back and a scale from the largest flat gain, so that nothing overflows.
4. Demosaic with the same parameters as a RAW panel today (AHD, camera color, daylight multipliers). A single frame without masters gives the same values as the RAW panel, within rounding.

### 4.3 Registration

- **Detector:** a new, small one: local maxima above a coarse background, then a centroid. It took 1.3 s for 16 frames. The detector of Align takes 8 s for one frame. Align keeps its own.
- **Reference:** the middle frame in file order among those with a normal star count.
- **Matching:** the common shift of the brightest stars, then neighbors within 8, 4 and 2 px with a homography and RANSAC. Each frame is matched to the reference only, so the time grows linearly.
- **Left out, with the reason:** fewer than 30 matches, a median residual above 1 px on stars the fit did not use, or fewer than half the stars of the group's median (clouds).
- **Warp:** one Lanczos resampling per frame, with a mask of the covered area. The reference is not resampled.

### 4.4 Brightness of the sky

Each frame gets a smooth offset per channel that brings its background to that of the reference. One number per frame is not enough: over the two hours of the Rho set the slope of the sky changed by about 230 counts between corners, more than three times the noise of one frame.

The offset is a surface of third order, fitted to the differences of 32 px cells. Cells that do not fit, such as moving trees, are dropped in six rounds. This matters at the treeline: a blurred difference put a false step of up to 63 (0.7 % of the sky) beside the trees of the Bolu set, and the fitted surface stayed within about 20. A surface this smooth cannot remove a nebula. The stack has the background of the reference frame.

### 4.5 Rejection

One method serves every number of frames. A sample is rejected when it is farther than *Limit* (3.0) times its **expected** deviation from the median of the pixel:

```text
expected² = gain * k * signal  +  gain² * r  +  (0.5 * local range)²
```

- `gain` is the flat correction at the pixel, 1 without flats. `k` and `r` are the measured noise of the set, per channel: the variance of the difference of two registered frames against the signal, fitted with both values at zero or above.
- `local range` is the largest minus the smallest value of the 3 x 3 neighborhood in a guide picture, the median of up to 5 frames. It allows for the small differences in position and sharpness at the edge of a star. A satellite is not in the guide, so it gets no allowance.
- After the first pass the mean of the kept samples replaces the median, and the test runs once more. The result is the mean of the kept samples.
- **Fast path:** if no sample is outside the limit around the plain mean, the mean is the result. That was the case for 99 % of the samples of the Rho set and 84 % of the Bolu set, where trees move through a quarter of the picture.
- **1 frame:** calibrated only. **2 frames:** mean, no rejection, because nobody can tell which of the two is wrong. The report says so.
- **Saturated:** a pixel is marked as clipped when more than half of its frames are saturated there. It takes the plain mean. The mark is stored, because after the flat correction the value alone no longer shows it.
- *Median* and *Mean* are the other two methods. Both use the same steps up to here.

**Why not the usual sigma clipping.** It measures the deviation from the same few samples it tests. With 10 frames or fewer, one outlier can never reach 3 sigma, whatever its brightness. The owner's H-alpha set has 3 frames.

### 4.6 Measured

16 frames of 24 MP each; trail of `SHZ_3689` in the Bolu set, about 10,800 high in its own frame; star peaks as the ratio to the plain mean, at the 5th percentile.

| Method | Trail, 16 frames | Trail, 3 frames | Star peaks, 16 | Star peaks, 3 |
|---|---:|---:|---:|---:|
| Mean | 850 | 3,731 | 1.00 | 1.00 |
| Known noise only | 44 | 114 | 0.83 | 0.70 |
| **With 0.5 x local range (chosen)** | **49** | **204** | **1.00** | **1.00** |
| With 1.0 x local range | 69 | 350 | 1.00 | 1.00 |

The star columns are from the Rho set. The noise of one Bolu frame is about 376 in the same units. The second row is the reason for the local range: the noise alone cuts the peaks of sharp stars.

- **With 3 frames** the rest of the trail is about as high as the noise of the stack, so a faint line can stay visible. With 16 frames it is about half of that noise.
- In the Bolu set 4 % of the peaks fell below half of the mean. On the picture they lie in the moving trees, and a few along lines like those of satellites.
- Subtracting the noise of the guide from the local range lowers the rest of the trail with 3 frames from 183 to 130, but cuts 1 % of the Rho stars by 7 % or more. It is not used.

## 5. The stack file

- A FITS file with 32-bit camera RGB (not white balanced), counts above the black level, plus the covered area, the clipped pixels and the number of kept samples. Siril and PixInsight should open the picture; this is checked in acceptance.
- It holds what the RAW panel takes from its file: camera, exposure time of **one** frame, aperture, ISO, focal length, daylight and as-shot white balance, and the color matrix. The program therefore treats it as camera RAW: linear, white balance adjustable later, clipped highlights known.
- It also holds the recipe: AstroMosaic version, settings, and the name, size, time and use of each frame and master. Names only, without folders.
- It is a result of the user, not a cache entry. It goes into the folder of the dialog, by default `stacks` beside the project. It is written under a temporary name and renamed when complete. An existing file is replaced only after a question (`--overwrite`).
- The same recipe on the same files finds the finished stack and does not compute it again.

## 6. Impact on the program

- **New:** `pipeline/stacking.py` (order of the steps), `pipeline/calibration.py`, `alignment/frame_match.py`, `pipeline/rejection.py`, `io/stack_file.py`, `cli/stack.py`, `ui/stack_dialog.py`. No Qt in the first five.
- **`io/raw.py`:** the development takes an optional calibrated mosaic. The color conversion takes float counts as well as the stored 16-bit values.
- **`open_panel`:** a FITS file with the stack marker opens as a camera RAW source. The marker is in the header, so other FITS files are read as before.
- **Code that asks for the file suffix** (`RAW_SUFFIXES`) to know whether a panel is RAW must ask the source instead: white balance in `cli/project.py`, three places in `ui/project_window.py` and two in `ui/project_settings.py`. The keep list of the decode cache in `pipeline/mosaic.py` must not expect a cache entry for a stack.
- **Vignetting:** a stack made with flats has no vignetting left, but a single frame of the same lens has. They must not share one vignetting curve ([ADR-0046](../../adr/0046-vignetting-per-channel.md)). The stack file says whether flats were used, and such panels form a group of their own for the tonal solve.
- **Project file:** the panel is saved as a stack, with manifest version 27. An older AstroMosaic then refuses the project instead of reading the file as an ordinary FITS picture. Projects without a stack keep their version. The recipe is in the stack file.
- **Trees and ground:** tracked frames blur the ground, and moving branches do not cancel. The stack is meant for the sky. The user takes the ground from single frames in a *Sky + Ground* project, as with stacks from other programs. The dialog says so after stacking.
- **H-alpha:** no change. A stack is marked as H-alpha like any panel.
- **Documents:** a new stage R13 in the [reorientation plan](../../core_base_update.md), a change of the exclusion in [Section 3.1 of the architecture plan](../../../astro_mosaic_python_first_architecture_en.md#31-first-end-to-end-slice), and an ADR for the rejection and the file. They follow the approval.

## 7. Speed and memory

Measured with the chosen method, alone on the owner's PC (20 threads), from the RAW files to the written picture:

| Step, 16 frames of 24 MP | Rho, calibrated | Bolu, no masters used |
|---|---:|---:|
| Masters, hot pixels | 8.3 s | not needed |
| Calibration and demosaic | 6.7 s | 10.0 s |
| Stars and matching | 1.6 s | 2.3 s |
| Warp | 6.8 s | 11.3 s |
| Sky surface | 1.2 s | 2.8 s |
| Noise model | 3.4 s | 6.1 s |
| Rejection | 13.3 s | 18.9 s |
| **Total** | **41 s** | **52 s** |

Masters are made once. The noise model reads far more samples than it needs.

| Set | Goal | Basis |
|---|---:|---|
| 16 frames, 24 MP | 45 s | Prototype 41 and 52 s |
| 84 frames, 24 MP | 4 min | Estimate from the steps above (about 3 and 4 min), not measured |

- Frames are decoded and warped a few at a time. The warped frames stay in memory when they fit the budget, otherwise in one temporary file, which is deleted at the end, on *Cancel* and on an error. 84 frames take 12.3 GB. The free space is checked before the start.
- The rejection takes the most time. If a profile shows that it misses the goal, it is improved within NumPy and OpenCV first.
- The rejection runs in strips. Their height follows from the memory budget and the number of frames.
- Only the libraries already in use: NumPy, OpenCV, SciPy, rawpy, Astropy.

## 8. Acceptance

On real data only: the owner's Bolu set (`pano_003`) and Rho set (84 lights, 7 darks, 15 flats, 15 bias).

1. One frame without masters equals the RAW panel within rounding.
2. The trail in `SHZ_3689` is at most 0.2 times the noise of one frame with 16 frames, and at most 0.6 times with 3 (prototype: 0.13 and 0.54).
3. The peaks of unsaturated stars keep at least 0.99 of the plain mean at the 5th percentile, with 3 and 16 frames, on both sets.
4. The noise of a stack of 16 is at most 0.30 of one frame. It is measured from two half stacks, each with its **own half of the masters**: their difference holds the noise of the masters and cancels the faint stars, which a measurement in one picture would count as noise. The same is measured without masters, to show what they add.
5. The Rho stack against the owner's PixInsight master, after registration and a linear fit per channel: noise and star width no worse than 1.05 times, and the brightness from center to corner within 2 %. Which lights and masters PixInsight used is checked first. In the trial the calibrated corners were on average brighter than the center; this comparison decides whether that is the sky or the flat.
6. The stacks of the Bolu set align, take *Auto color* and the H-alpha blend, and export in one project.
7. The times of Section 7, from a cold start.
8. *Cancel*, a full disk, a damaged frame, mixed cameras, two frames and one frame end with a clear message and no partial file.

Synthetic data is used only for unit tests of the calibration arithmetic and the rejection rule.

## 9. Order of work

Each step can be used and checked by itself.

1. Calibration, registration, rejection and the stack file, with the CLI. Acceptance 1 to 5, 7 and 8.
2. The stack as a panel: opening, white balance, vignetting groups. Acceptance 6.
3. The dialog with groups.

The work starts on a new branch from the local `main`, which holds the H-alpha blend since 2026-12-27.

## 10. Calls made by the lead

The owner can change any of them: groups are proposed and never final; a master that does not fit is left out unless forced; masters are not scaled; *H-alpha* is never guessed; two frames get no rejection; the stack lies beside the project as a FITS file; weights by quality wait for a later version.
