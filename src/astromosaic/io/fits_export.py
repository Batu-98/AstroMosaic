"""Write a tiled science image and binary coverage into an atomic FITS export."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from shutil import disk_usage

from astropy.io import fits

from astromosaic.io.atomic import atomic_binary_file
from astromosaic.io.raster import RasterMosaicWriter

_FITS_BLOCK_SIZE = 2880


def validate_fits_output_suffix(path: Path) -> None:
    if path.suffix.lower() not in {".fits", ".fit", ".fts"}:
        raise ValueError("The FITS output path must end in .fits, .fit, or .fts.")


def _padded_size(size: int) -> int:
    return ((size + _FITS_BLOCK_SIZE - 1) // _FITS_BLOCK_SIZE) * _FITS_BLOCK_SIZE


def _image_header(header: fits.Header, width: int, height: int, bitpix: int) -> bytes:
    header["BITPIX"] = bitpix
    header["NAXIS"] = 2
    header.set("NAXIS1", width, after="NAXIS")
    header.set("NAXIS2", height, after="NAXIS1")
    encoded: str = header.tostring()
    return encoded.encode("ascii")


def flip_rows_header(header: fits.Header, height: int) -> fits.Header:
    """A copy of ``header`` whose WCS describes the same raster with its rows reversed.

    Output grids are stored top-down (row 0 north, ``CDELT2 < 0``); FITS readers show row 0
    at the bottom, so FITS exports store the rows bottom-up with this header.
    """
    flipped = header.copy()
    if "CRPIX2" in flipped:
        flipped["CRPIX2"] = height + 1 - float(flipped["CRPIX2"])
    if "CD1_1" in flipped or "CD2_2" in flipped:
        # The linear matrix times diag(1, -1): the second column changes sign.
        for key in ("CD1_2", "CD2_2"):
            if key in flipped:
                flipped[key] = -float(flipped[key])
    elif "CRPIX2" in flipped:
        # diag(CDELT) PC diag(1, -1) = diag(CDELT1, -CDELT2) F PC F with F = diag(1, -1).
        flipped["CDELT2"] = -float(flipped.get("CDELT2", 1.0))
        for key in ("PC1_2", "PC2_1"):
            if key in flipped:
                flipped[key] = -float(flipped[key])
    return flipped


@contextmanager
def open_fits_mosaic(
    path: Path,
    width: int,
    height: int,
    header: fits.Header,
    max_output_bytes: int,
    *,
    layers: bool = False,
    publish_check: Callable[[], None] | None = None,
) -> Iterator[RasterMosaicWriter]:
    """Publish only after all tiles are written and flushed, without replacing an existing file."""
    path = path.absolute()
    validate_fits_output_suffix(path)

    primary = fits.PrimaryHDU(header=flip_rows_header(header, height)).header
    primary.set("EXTEND", True, after="NAXIS")
    if layers:
        primary["LAYERS"] = (True, "Layer contribution raster present")
    pixels_header = _image_header(primary, width, height, -32)
    coverage_header = _image_header(fits.ImageHDU(name="COVERAGE").header, width, height, 8)
    pixel_count = width * height
    extension_offset = len(pixels_header) + _padded_size(4 * pixel_count)
    coverage_offset = extension_offset + len(coverage_header)
    total_size = coverage_offset + _padded_size(pixel_count)
    layers_header = None
    layers_offset = None
    if layers:
        layers_header = _image_header(fits.ImageHDU(name="LAYERS").header, width, height, 8)
        layers_offset = total_size + len(layers_header)
        total_size = layers_offset + _padded_size(pixel_count)
    if total_size > max_output_bytes:
        raise ValueError("The FITS mosaic exceeds the configured output byte limit.")
    if total_size > disk_usage(path.parent).free:
        raise OSError("There is insufficient disk space for the FITS mosaic.")

    with atomic_binary_file(path, publish_check=publish_check) as stream:
        stream.truncate(total_size)
        stream.write(pixels_header)
        primary_end = len(pixels_header) + 4 * pixel_count
        stream.seek(primary_end)
        stream.write(bytes(extension_offset - primary_end))
        stream.seek(extension_offset)
        stream.write(coverage_header)
        coverage_end = coverage_offset + pixel_count
        stream.seek(coverage_end)
        stream.write(bytes(_padded_size(pixel_count) - pixel_count))
        if layers_header is not None and layers_offset is not None:
            stream.write(layers_header)
            stream.seek(layers_offset + pixel_count)
            stream.write(bytes(_padded_size(pixel_count) - pixel_count))
        yield RasterMosaicWriter(
            stream,
            width,
            len(pixels_header),
            coverage_offset,
            ">f4",
            layers_offset,
            bottom_up_height=height,
        )
