"""Write tiles into reserved row-major rasters in one file."""

from typing import IO, Any

import numpy as np
from numpy.typing import NDArray

from astromosaic.core import Region, Tile


class RasterMosaicWriter:
    def __init__(
        self,
        stream: IO[bytes],
        width: int,
        pixels: int,
        coverage: int | None,
        pixel_dtype: str,
        layers: int | None = None,
        *,
        alpha: bool = False,
        bottom_up_height: int | None = None,
        plane_pixels: int | None = None,
    ) -> None:
        """``alpha`` adds binary coverage as a fourth sample of the pixels.

        ``bottom_up_height`` stores the rows of a raster that tall in reverse order.
        ``plane_pixels`` stores each channel as its own raster of that many pixels.
        """
        self._stream = stream
        self._width = width
        self._bottom_up_height = bottom_up_height
        self._pixels_offset = pixels
        self._coverage_offset = coverage
        self._pixel_dtype = np.dtype(pixel_dtype)
        self._layers_offset = layers
        self._alpha = alpha
        self._plane_pixels = plane_pixels

    def _write_rectangle(self, offset: int, region: Region, raw: memoryview, stride: int) -> None:
        pixel_bytes = stride // region.width
        if self._bottom_up_height is not None:
            line = self._width * pixel_bytes
            last = offset + (self._bottom_up_height - 1 - region.y) * line + region.x * pixel_bytes
            if region.width == self._width:
                rows = np.frombuffer(raw, np.uint8).reshape(region.height, stride)
                self._stream.seek(last - (region.height - 1) * line)
                self._stream.write(memoryview(np.ascontiguousarray(rows[::-1])).cast("B"))
                return
            for row in range(region.height):
                self._stream.seek(last - row * line)
                self._stream.write(raw[row * stride : (row + 1) * stride])
            return
        start = offset + (region.y * self._width + region.x) * pixel_bytes
        if region.width == self._width:
            self._stream.seek(start)
            self._stream.write(raw)
            return
        for row in range(region.height):
            self._stream.seek(start + row * self._width * pixel_bytes)
            self._stream.write(raw[row * stride : (row + 1) * stride])

    def write_samples(self, offset: int, region: Region, samples: NDArray[Any]) -> None:
        """Write the samples of ``region`` into the raster that starts at ``offset``."""
        if samples.ndim == 3 and self._plane_pixels is not None:
            plane = self._plane_pixels * samples.itemsize
            for channel in range(samples.shape[2]):
                self.write_samples(offset + channel * plane, region, samples[..., channel])
            return
        raw = np.ascontiguousarray(samples)
        self._write_rectangle(
            offset, region, memoryview(raw).cast("B"), raw.nbytes // region.height
        )

    def write(self, tile: Tile, contributions: NDArray[np.uint8] | None = None) -> None:
        if (self._layers_offset is None) != (contributions is None):
            raise ValueError("The output requires a consistent layer contribution raster.")
        dtype = self._pixel_dtype
        if self._alpha:
            opaque = np.iinfo(dtype).max if dtype.kind == "u" else 1
            pixels = np.zeros((*tile.valid.shape, 4), dtype=dtype)
            np.copyto(pixels[..., :3], tile.pixels, where=tile.valid[..., None], casting="unsafe")
            pixels[..., 3][tile.valid] = opaque
        else:
            pixels = np.ascontiguousarray(tile.pixels, dtype=dtype)
        self.write_samples(self._pixels_offset, tile.region, pixels)
        if self._coverage_offset is not None:
            self.write_samples(self._coverage_offset, tile.region, tile.valid.astype(np.uint8))
        if self._layers_offset is not None and contributions is not None:
            self.write_samples(self._layers_offset, tile.region, contributions)
