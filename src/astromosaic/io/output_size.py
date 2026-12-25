"""Smallest file size of a mosaic export, known before its destination is chosen."""

from typing import Literal

type OutputFormatName = Literal["TIFF", "FITS", "XISF"]


def minimum_output_bytes(
    format_name: OutputFormatName,
    width: int,
    height: int,
    channels: int,
    *,
    layers: bool = False,
    photo: bool = False,
) -> int:
    """Bytes of the pixel, coverage and layer rasters.

    Headers, metadata and block padding add a few KiB, so a file is always larger than
    this. The writers check the exact size against the output limit.
    """
    if photo:
        if format_name != "TIFF" or layers:
            raise ValueError("Photo exports are TIFF files without a layer raster.")
        return width * height * 2 * (channels + 1)  # UInt16 with an alpha channel
    return width * height * (4 * channels + 1 + int(layers))
