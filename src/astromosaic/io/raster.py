"""Write tiles into reserved row-major rasters in one file."""

from typing import IO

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
        bottom_up_height: int | None = None,
    ) -> None:
        """``bottom_up_height`` stores the rows of a raster that tall in reverse order."""
        self._stream = stream
        self._width = width
        self._bottom_up_height = bottom_up_height
        self._pixels_offset = pixels
        self._coverage_offset = coverage
        self._pixel_dtype = pixel_dtype
        self._layers_offset = layers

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

    def write(self, tile: Tile, contributions: NDArray[np.uint8] | None = None) -> None:
        if (self._layers_offset is None) != (contributions is None):
            raise ValueError("The output requires a consistent layer contribution raster.")
        if self._coverage_offset is None:
            # Photo TIFF coverage is stored as binary associated alpha.
            pixels = np.zeros((*tile.valid.shape, 4), dtype=self._pixel_dtype)
            np.copyto(pixels[..., :3], tile.pixels, where=tile.valid[..., None], casting="unsafe")
            np.multiply(tile.valid, np.uint16(65535), out=pixels[..., 3])
        else:
            pixels = np.ascontiguousarray(tile.pixels, dtype=self._pixel_dtype)
        self._write_rectangle(
            self._pixels_offset,
            tile.region,
            memoryview(pixels).cast("B"),
            pixels.nbytes // tile.region.height,
        )
        if self._coverage_offset is not None:
            coverage = np.ascontiguousarray(tile.valid, dtype=np.uint8)
            self._write_rectangle(
                self._coverage_offset, tile.region, memoryview(coverage).cast("B"), tile.region.width
            )
        if self._layers_offset is not None and contributions is not None:
            raw = memoryview(np.ascontiguousarray(contributions)).cast("B")
            self._write_rectangle(self._layers_offset, tile.region, raw, tile.region.width)
