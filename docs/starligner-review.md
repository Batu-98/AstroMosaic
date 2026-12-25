# Starligner review

Reviewed on 2026-12-25 from the public website, user guide and changelog of version 0.3.0. The application was not installed or run, so every statement about Starligner is the vendor's own claim. AstroMosaic was checked in the source of `main` at `8abcdc8`.

## Summary

Starligner complements AstroMosaic more than it competes with it. It does not build a mosaic. It takes a finished panorama as the reference and places other frames on it by their stars: H-alpha frames, meteor frames, and tracked or stacked sky frames. AstroMosaic builds the panorama and has no way to place a frame on a panorama that another program made.

The most useful idea for AstroMosaic is that missing step. [Design draft](superpowers/specs/2026-12-25-panorama-reference-design.md) · [Q-079](../questions_open_topics.md#q-079---align-frames-to-a-finished-panorama)

## The product

| Area | What the vendor states |
| --- | --- |
| Workflow | Setup, Registration, View, Meteor Training, Export |
| Reference | A stitched panorama or a single image, as TIFF, PNG or JPG |
| Frames | RGB or grayscale TIFF, 8 or 16 bits. RAW files must be developed elsewhere first |
| Alignment | Matches star patterns, corrects lens distortion and resamples each frame once. A Gaia catalog is optional for difficult frames; the changelog says the reference is matched to it too |
| Panorama seams | An experimental local correction, on by default, follows small stitching errors in the panorama |
| Check | Keeps some stars out of the fit and measures them afterwards. The demo frame shows a median of 0.72 px and a P95 of 2.82 px. One documented rejection limit is a held-out median of 3.00 px |
| Statuses | Registered, registered with warning, rejected, failed and others, each with a reason |
| Coverage rule | Below 80% of the frame on the panorama gives a warning. Below 20% is rejected unless the user allows it |
| Review | Blink, opacity, blend mode and level controls in the preview, held-out star vectors, an error map and a CSV of the results |
| H-alpha blending | Left to the user. The guide exports the frames as layers and suggests *Lighten* or *Screen* in a photo editor. It describes no blend into the red channel and no blended output |
| Output | One file per frame (TIFF, PNG, JPG), optionally at the panorama's exact size with transparency, or one layered PSB up to 20 GB |
| Meteors | Finds trails, lets the user correct them in an editor and writes each trail as its own layer |
| Platforms | Apple silicon Macs with macOS 26, and Windows 10 or 11 x64 |
| Technology | Python 3.14, PySide6, NumPy, SciPy, OpenCV, Numba and tifffile, from its license page |
| History | 0.1.0 on 2026-11-26, 0.3.0 on 2026-12-21 |
| Price | One payment of EUR 109.99 plus tax until 31 December, then EUR 138.99. The lowest price of the previous 30 days is also EUR 109.99 |

**Limits the vendor names or that follow from the guide**

- No RAW input.
- Layered PSB export needs a separate ImageMagick 7 installation.
- An account is required, and offline use ends seven days after the last license check.
- Placement beyond the edge of the panorama is approximate.
- The installers are not signed. AstroMosaic has the same limit ([Q-065](../questions_open_topics.md#q-065---smart-app-control-blocks-the-unsigned-windows-launchers)).

## Comparison

| | Starligner | AstroMosaic |
| --- | --- | --- |
| Builds the panorama | No | Yes, with separate sky and ground layers |
| Camera RAW | No | Yes, in the 0.5.0 betas |
| Places frames on a finished panorama | Its main purpose | No |
| H-alpha | Layers over a color panorama, blended elsewhere | [Per-band products](phase-5c.md) on one grid, inside one project |
| Meteors | Detection, editor and layers | No |
| Layered Photoshop file | Yes | No |
| Alignment figures in the interface | Per frame, against the panorama | Per link and per plate solve |
| Blink comparison | Yes | No |
| License | Paid, closed source | Free, GPL-3.0 |

## What to take from it

In order of value. These are recommendations; the owner decides.

1. **Align frames to a finished panorama.** The largest gap. The star catalog and the camera model are a good base. The hard part is recovering the unknown projection and the stitching errors of the panorama. [Design draft](superpowers/specs/2026-12-25-panorama-reference-design.md)
2. **H-alpha blended into the red channel.** Starligner leaves this to a photo editor. A strength control with a live preview would set AstroMosaic apart. The owner asked for it on 2026-12-25; it is in the [design draft](superpowers/specs/2026-12-25-panorama-reference-design.md#55-h-alpha-blend).
3. **Layered output for photo editors.** Sky, ground and H-alpha as layers of one file, without ImageMagick. [`psdtags`](https://pypi.org/project/psdtags/) (BSD-3-Clause) writes layered TIFF and names Photoshop, Affinity Photo and Krita as readers. Its author calls the API unstable and the testing limited, so it needs a trial first. The file size limit of layered TIFF in Photoshop is also unchecked.
4. **Blink and plain statuses.** A short status with a reason for each frame, such as *Aligned, check the edges*. Probably the cheapest item, because AstroMosaic already measures held-out residuals.
5. **Meteors.** Not recommended now. Detection and an editor are a product of their own, outside the goal of the [reorientation plan](core_base_update.md#11-intended-product).

Its website also explains the product quickly with a before-and-after slider and a demo that shows real measurements. The same would suit an AstroMosaic page.

## Sources

Read on 2026-12-25: [home page](https://starligner.com/), [changelog](https://starligner.com/changelog), [download](https://starligner.com/download), [open-source licenses](https://starligner.com/open-source), [H-alpha guide](https://starligner.com/h-alpha-panorama), and the guide pages on [setup](https://starligner.com/guide/setup), [registration](https://starligner.com/guide/registration), [viewing](https://starligner.com/guide/view), [meteors](https://starligner.com/guide/meteor-training), [export](https://starligner.com/guide/export), [settings](https://starligner.com/guide/settings) and [messages](https://starligner.com/guide/messages).
