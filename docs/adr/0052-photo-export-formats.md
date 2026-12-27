# ADR-0052 Photo exports in four formats

- **Date** 2026-12-27
- **Status** Implemented and merged into the local `main` (`44a21bf`). Extends [ADR-0028](0028-transparent-photo-tiff.md); the default photo TIFF is unchanged.

## Context

A photo export wrote only a 16-bit sRGB TIFF with alpha. The owner asked for FITS, JPEG and PNG, for a choice of bit depth, JPEG quality and alpha channel, and for a FITS file that holds all the data it can. [Design](../superpowers/specs/2026-12-27-photo-export-formats-design.md)

## Decision

- The suffix of the output selects the format. `PhotoOptions` holds the choices and `PhotoEncoding` the resolved ones (`io/output_format.py`). An option that a format lacks is an error.
- TIFF (8, 16 or 32 bits), PNG (8 or 16) and JPEG (8) hold the picture with the chosen tone. Codes are rounded once, from the float picture. A TIFF without alpha keeps its coverage in a SubIFD.
- **FITS holds everything:** the linear RGB cube before the tone, with WCS and history, and the extensions `COVERAGE` and `DISPLAY` (UInt16 sRGB with the tone). A composition adds `LAYERS` and `GROUND_WEIGHT`.
- A FITS photo is always drawn by the CPU. The GPU export of [ADR-0051](0051-optional-gpu-export.md) has no layer codes and no ground weight.
- PNG and JPEG cannot take tiles in any order. The tiles go to a temporary raster beside the output, which is encoded at the end and deleted. PNG strips are compressed in threads; `imagecodecs` encodes JPEG from the mapped raster.
- **Output limit:** a grid that the project's limit accepts as the default photo TIFF is accepted in every encoding. Otherwise the 2 GiB default would refuse the FITS of an ordinary panorama. The disk space is still checked.
- The scientific export stays float32 and also writes RGB FITS, as a cube with one plane per channel.

## Consequences

- A FITS composition takes 24 bytes per pixel, three times the default TIFF.
- PNG and JPEG carry the sRGB profile but no WCS.
- A JPEG side holds at most 65,500 pixels, the limit of libjpeg.
- AstroMosaic reopens the 16-bit photo TIFF only. It refuses the 8-bit and 32-bit ones, and does not read RGB FITS.
