# Photo export formats: design and plan

- **Date** 2026-12-27
- **Status** Settled with the owner in conversation on 2026-12-27; work runs on branch `photo-export-formats`.

## Intent

Photo export writes only a UInt16 sRGB TIFF. The owner wants FITS, JPEG and PNG as well, with a selectable bit depth, JPEG quality and alpha channel, and a FITS file that holds all the data it can.

## Photo formats

Defaults are in bold.

| Format | Bit depth | Uncovered canvas | Other |
|---|---|---|---|
| TIFF | 8, **16**, 32 (float) | **alpha**, or black with a coverage SubIFD | sRGB profile, WCS |
| PNG | 8, **16** | **alpha**, or black | sRGB profile |
| JPEG | 8 | black | quality 1-100 (**95**), 4:4:4, sRGB profile |
| FITS | 16, **32** (float) | coverage extension | see below |

- TIFF, PNG and JPEG hold the picture with the chosen tone. Codes are rounded once, from the float picture.
- The default TIFF keeps its present samples and layout.
- JPEG sides are limited to 65,500 px, the libjpeg limit. The dialog disables the format above it.
- AstroMosaic reopens the 16-bit photo TIFF only. RGB FITS is not an input format.

## FITS content

There is no content choice: one file holds everything.

| HDU | Data | Present |
|---|---|---|
| primary | linear RGB cube after color and brightness matching, before tone; WCS and history | always |
| `COVERAGE` | UInt8 0/1 | always |
| `LAYERS` | UInt8 contribution codes | composition |
| `GROUND_WEIGHT` | Float32 ground blend weight | composition |
| `DISPLAY` | UInt16 sRGB cube with the chosen tone | always |

- Rows are stored bottom-up like every FITS export.
- The 16-bit primary holds 0-1 scaled to 0-65535 with `BZERO = 32768`; values outside 0-1 clip. The dialog says so.
- Uncovered primary samples are NaN in float and 0 in 16 bits.
- A FITS photo renders on the CPU, because the GPU export delivers no layer codes or weights.

The scientific export stays float32 and gains RGB FITS.

## Interface

- Dialog: format buttons, then only the options of the selected format. The size estimate follows them, and the last options are remembered.
- CLI `project export-photo`: the suffix selects the format; `--bit-depth`, `--quality`, `--no-alpha`. An option that the format lacks is an error.

## Approaches

1. **One writer per format behind the present tile loop (chosen).** Tiles go to disk as they are rendered. PNG and JPEG spool the raw picture to a temporary file beside the output and encode from it.
2. Convert a finished photo TIFF. Simple, but FITS would lose the linear data and float TIFF its precision.
3. Encode from memory with `imagecodecs`. Shorter, but needs a full output-sized buffer.

PNG is written by strips with `zlib` in threads. `imagecodecs` encodes JPEG from the memory-mapped spool; only the compressed result is in memory.

## Plan

1. `io/photo_encoding.py`: options, their defaults and validation; `minimum_output_bytes` uses them.
2. Writers: TIFF variants, RGB and photo FITS, PNG and JPEG; `encode_photo_tile` takes the bit depth.
3. `_write_raster` and the composition: ground weight per tile, format selection, header history.
4. CLI options, then the dialog and its preferences.
5. Tests that reopen each file with an independent reader, cancellation and limits, then the full suite.
6. Guide, ADR, journal.
