"""Write a tiled science image and binary coverage into an atomic FITS export."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from shutil import disk_usage
from typing import IO

import numpy as np
from astropy.io import fits
from numpy.typing import NDArray

from astromosaic.core import Tile
from astromosaic.io.atomic import atomic_binary_file
from astromosaic.io.output_format import PhotoEncoding
from astromosaic.io.raster import RasterMosaicWriter

_FITS_BLOCK_SIZE = 2880


def validate_fits_output_suffix(path: Path) -> None:
    if path.suffix.lower() not in {".fits", ".fit", ".fts"}:
        raise ValueError("The FITS output path must end in .fits, .fit, or .fts.")


def _padded_size(size: int) -> int:
    return ((size + _FITS_BLOCK_SIZE - 1) // _FITS_BLOCK_SIZE) * _FITS_BLOCK_SIZE


def _image_header(
    header: fits.Header, width: int, height: int, bitpix: int, channels: int = 1
) -> bytes:
    header["BITPIX"] = bitpix
    header["NAXIS"] = 2 if channels == 1 else 3
    header.set("NAXIS1", width, after="NAXIS")
    header.set("NAXIS2", height, after="NAXIS1")
    if channels > 1:
        header.set("NAXIS3", channels, after="NAXIS2")
    if bitpix == 16:  # the FITS convention for unsigned 16-bit samples
        header["BSCALE"] = 1.0
        header["BZERO"] = 32768.0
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


def _unsigned_codes(codes: NDArray[np.float32]) -> NDArray[np.int16]:
    """Integer codes 0-65535 as FITS stores them, less the ``BZERO`` of 32768."""
    return (codes - np.float32(32768)).astype(">i2")


class FitsPhotoWriter:
    """The tiles of a photo: first the linear one, then the same tile with its display codes."""

    def __init__(
        self, raster: RasterMosaicWriter, offsets: dict[str, int], bit_depth: int
    ) -> None:
        self._raster = raster
        self._offsets = offsets
        self._bit_depth = bit_depth

    def write_linear(
        self,
        tile: Tile,
        contributions: NDArray[np.uint8] | None,
        ground_weight: NDArray[np.float32] | None,
        halpha: NDArray[np.float32] | None = None,
    ) -> None:
        """Write the linear tile; ``halpha`` is the light that only the display picture gets."""
        extras = {"LAYERS": contributions, "GROUND_WEIGHT": ground_weight, "HALPHA": halpha}
        if any((name in self._offsets) != (data is not None) for name, data in extras.items()):
            raise ValueError("The output requires consistent layer rasters.")
        if self._bit_depth == 32:
            linear = np.where(tile.valid[..., None], tile.pixels, np.float32(np.nan))
            samples = linear.astype(">f4")
        else:
            unit = np.where(tile.valid[..., None], tile.pixels, np.float32(0))
            samples = _unsigned_codes(np.rint(np.clip(unit, 0, 1) * np.float32(65535)))
        self._raster.write_samples(self._offsets["PRIMARY"], tile.region, samples)
        self._raster.write_samples(
            self._offsets["COVERAGE"], tile.region, tile.valid.astype(np.uint8)
        )
        if contributions is not None:
            self._raster.write_samples(self._offsets["LAYERS"], tile.region, contributions)
        if ground_weight is not None:
            self._raster.write_samples(
                self._offsets["GROUND_WEIGHT"], tile.region, ground_weight.astype(">f4")
            )
        if halpha is not None:
            self._raster.write_samples(self._offsets["HALPHA"], tile.region, halpha.astype(">f4"))

    def write(self, tile: Tile, contributions: NDArray[np.uint8] | None = None) -> None:
        """Write the tile after ``encode_photo_tile`` at 16 bits."""
        self._raster.write_samples(
            self._offsets["DISPLAY"], tile.region, _unsigned_codes(tile.pixels)
        )


@contextmanager
def _open_rasters(
    path: Path,
    width: int,
    height: int,
    rasters: list[tuple[str, fits.Header, int, int]],
    max_output_bytes: int,
    publish_check: Callable[[], None] | None,
) -> Iterator[tuple[IO[bytes], dict[str, int]]]:
    """Reserve one HDU for each (name, header, BITPIX, channels); yield their data offsets."""
    offsets: dict[str, int] = {}
    headers = []
    total_size = 0
    for name, header, bitpix, channels in rasters:
        encoded = _image_header(header, width, height, bitpix, channels)
        headers.append((total_size, encoded))
        offsets[name] = total_size + len(encoded)
        total_size = offsets[name] + _padded_size(
            width * height * channels * abs(bitpix) // 8
        )
    if total_size > max_output_bytes:
        raise ValueError("The FITS mosaic exceeds the configured output byte limit.")
    if total_size > disk_usage(path.parent).free:
        raise OSError("There is insufficient disk space for the FITS mosaic.")
    with atomic_binary_file(path, publish_check=publish_check) as stream:
        stream.truncate(total_size)  # the block padding stays zero
        for position, encoded in headers:
            stream.seek(position)
            stream.write(encoded)
        yield stream, offsets


def _primary_header(header: fits.Header, height: int, layers: bool) -> fits.Header:
    primary = fits.PrimaryHDU(header=flip_rows_header(header, height)).header
    primary.set("EXTEND", True, after="NAXIS")
    if layers:
        primary["LAYERS"] = (True, "Layer contribution raster present")
    return primary


def _extension(name: str) -> fits.Header:
    return fits.ImageHDU(name=name).header


@contextmanager
def open_fits_mosaic(
    path: Path,
    width: int,
    height: int,
    header: fits.Header,
    max_output_bytes: int,
    *,
    channels: int = 1,
    layers: bool = False,
    publish_check: Callable[[], None] | None = None,
) -> Iterator[RasterMosaicWriter]:
    """Publish only after all tiles are written and flushed, without replacing an existing file.

    An RGB mosaic is a cube with one plane for each channel.
    """
    path = path.absolute()
    validate_fits_output_suffix(path)
    rasters = [
        ("PRIMARY", _primary_header(header, height, layers), -32, channels),
        ("COVERAGE", _extension("COVERAGE"), 8, 1),
    ]
    if layers:
        rasters.append(("LAYERS", _extension("LAYERS"), 8, 1))
    with _open_rasters(
        path, width, height, rasters, max_output_bytes, publish_check
    ) as (stream, offsets):
        yield RasterMosaicWriter(
            stream,
            width,
            offsets["PRIMARY"],
            offsets["COVERAGE"],
            ">f4",
            offsets.get("LAYERS"),
            bottom_up_height=height,
            plane_pixels=width * height,
        )


@contextmanager
def open_fits_photo(
    path: Path,
    width: int,
    height: int,
    header: fits.Header,
    max_output_bytes: int,
    encoding: PhotoEncoding,
    *,
    layers: bool = False,
    halpha: bool = False,
    publish_check: Callable[[], None] | None = None,
) -> Iterator[FitsPhotoWriter]:
    """One file with the linear photo, its coverage and layers, and the display picture.

    ``halpha`` adds the H-alpha light of the display picture, which the linear photo lacks.
    """
    path = path.absolute()
    validate_fits_output_suffix(path)
    primary = _primary_header(header, height, layers)
    if not layers:
        primary.remove("LAYERS", ignore_missing=True)
    display = _extension("DISPLAY")
    display["COLORSPC"] = ("sRGB", "Encoded picture with the chosen tone")
    rasters = [
        ("PRIMARY", primary, -32 if encoding.bit_depth == 32 else 16, 3),
        ("COVERAGE", _extension("COVERAGE"), 8, 1),
    ]
    if layers:
        rasters.append(("LAYERS", _extension("LAYERS"), 8, 1))
        rasters.append(("GROUND_WEIGHT", _extension("GROUND_WEIGHT"), -32, 1))
    if halpha:
        light = _extension("HALPHA")
        light["COMMENT"] = "Linear H-alpha light, only in DISPLAY and not in the primary image"
        rasters.append(("HALPHA", light, -32, 1))
    rasters.append(("DISPLAY", display, 16, 3))
    with _open_rasters(
        path, width, height, rasters, max_output_bytes, publish_check
    ) as (stream, offsets):
        raster = RasterMosaicWriter(
            stream, width, offsets["PRIMARY"], None, ">f4",
            bottom_up_height=height, plane_pixels=width * height,
        )
        yield FitsPhotoWriter(raster, offsets, encoding.bit_depth)
