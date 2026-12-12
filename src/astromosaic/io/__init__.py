"""Read linear panels through a common bounded tile interface."""

from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

import numpy as np
from astropy.io.fits import Header
from numpy.typing import NDArray

from astromosaic.core import PanelDescriptor, Region, SourceFingerprint, Tile
from astromosaic.core.masks import EDGE_REFINE_MARK, FOREGROUND, SKY, ContentReach, SourceMask
from astromosaic.io.fits import open_fits_panel

if TYPE_CHECKING:
    from astromosaic.io.tiff_metadata import TiffPhotoMetadata

TIFF_SUFFIXES = {".tif", ".tiff"}
XISF_SUFFIX = ".xisf"
SkyMask = Path | SourceMask


class PanelSource(Protocol):
    @property
    def descriptor(self) -> PanelDescriptor: ...
    @property
    def header(self) -> Header: ...
    @property
    def sky_mask_fingerprint(self) -> SourceFingerprint | str | None: ...
    @property
    def photo_metadata(self) -> "TiffPhotoMetadata | None": ...
    def tile_bytes(self, region: Region) -> int: ...
    def read_tile(self, region: Region, *, halo: int = 0) -> Tile: ...


class LabelRefiner(Protocol):
    """Sharpens a mask's labels on the pixels they cover; needs ``halo`` pixels around a tile."""

    @property
    def halo(self) -> int: ...
    def refine(
        self, pixels: NDArray[np.floating], valid: NDArray[np.bool_], labels: NDArray[np.uint8]
    ) -> NDArray[np.uint8]: ...


class _ContentSelectedSource:
    def __init__(
        self,
        source: PanelSource,
        mask: SourceMask,
        label: int,
        max_tile_bytes: int,
        refiner: LabelRefiner | None = None,
    ) -> None:
        panel = source.descriptor
        if mask.source_size != (panel.width, panel.height):
            raise ValueError("The saved content mask does not match the source dimensions.")
        provenance = "project-sky-mask" if label == SKY else "project-foreground-mask"
        marks = (provenance, EDGE_REFINE_MARK) if refiner is not None else (provenance,)
        self.descriptor = replace(panel, mask_provenance=panel.mask_provenance + marks)
        self.sky_mask_fingerprint = mask.sky_fingerprint if label == SKY else None
        # Ground content has no sky fingerprint; its identity keeps the decode cache apart.
        self.content_key = mask.foreground_fingerprint if label == FOREGROUND else None
        self.photo_metadata = source.photo_metadata
        self._source = source
        self._mask = mask
        self._label = label
        self._refiner = refiner
        self._max_tile_bytes = max_tile_bytes

    @property
    def header(self) -> Header:
        return self._source.header

    @property
    def coarse(self) -> PanelSource:
        """The same content selected by the saved mask cells alone, without edge refinement:
        no halo is read around a tile, for small reads such as star cutouts."""
        if self._refiner is None:
            return self
        return _ContentSelectedSource(self._source, self._mask, self._label, self._max_tile_bytes)

    @property
    def content_reach(self) -> ContentReach:
        """Refined edges move labels only within the refiner's halo of a boundary."""
        halo = self._refiner.halo if self._refiner is not None else 0
        return ContentReach(self._mask, self._label, halo)

    def tile_bytes(self, region: Region) -> int:
        halo = self._refiner.halo if self._refiner is not None else 0
        grown = Region(region.x, region.y, region.width + 2 * halo, region.height + 2 * halo)
        per_pixel = 2 if self._refiner is None else 6
        mask_bytes = per_pixel * grown.width * grown.height + 32 * (grown.width + grown.height)
        return self._source.tile_bytes(grown) + mask_bytes

    def read_tile(self, region: Region, *, halo: int = 0) -> Tile:
        actual = region.with_halo(self.descriptor.width, self.descriptor.height, halo)
        if self.tile_bytes(actual) > self._max_tile_bytes:
            raise ValueError("The content-selected tile exceeds the configured byte budget.")
        if self._refiner is None:
            tile = self._source.read_tile(actual)
            np.logical_and(tile.valid, self._mask.read_labels(actual) == self._label, out=tile.valid)
            tile.pixels[~tile.valid] = np.nan
            return tile
        grown = actual.with_halo(
            self.descriptor.width, self.descriptor.height, self._refiner.halo
        )
        wide = self._source.read_tile(grown)
        labels = self._refiner.refine(wide.pixels, wide.valid, self._mask.read_labels(grown))
        rows = slice(actual.y - grown.y, actual.y - grown.y + actual.height)
        columns = slice(actual.x - grown.x, actual.x - grown.x + actual.width)
        valid = wide.valid[rows, columns] & (labels[rows, columns] == self._label)
        pixels = wide.pixels[rows, columns].copy()
        pixels[~valid] = np.nan
        return Tile(actual, pixels, valid)


def select_content(
    source: PanelSource,
    mask: SourceMask,
    label: int,
    max_tile_bytes: int,
    refiner: LabelRefiner | None = None,
) -> PanelSource:
    """The pixels of ``source`` that ``mask`` gives ``label``, optionally with refined edges."""
    return _ContentSelectedSource(source, mask, label, max_tile_bytes, refiner)


@contextmanager
def open_panel(
    path: Path,
    *,
    max_tile_bytes: int = 32 * 1024**2,
    sky_mask: SkyMask | None = None,
    foreground_mask: SourceMask | None = None,
    keep_icc: bool = False,
) -> Iterator[PanelSource]:
    if sky_mask is not None and foreground_mask is not None:
        raise ValueError("Choose one content selection per source reader.")
    supplied = sky_mask if isinstance(sky_mask, Path) else None
    opened: AbstractContextManager[PanelSource]
    suffix = path.suffix.lower()
    if suffix in TIFF_SUFFIXES:
        from astromosaic.io.tiff import open_tiff_panel

        opened = open_tiff_panel(
            path, max_tile_bytes=max_tile_bytes, sky_mask=supplied, keep_icc=keep_icc
        )
    elif suffix == XISF_SUFFIX:
        from astromosaic.io.xisf import open_xisf_panel

        opened = open_xisf_panel(path, max_tile_bytes=max_tile_bytes, sky_mask=supplied)
    else:
        opened = open_fits_panel(
            path, max_tile_bytes=max_tile_bytes, memmap=False, sky_mask=supplied
        )
    with opened as source:
        if isinstance(sky_mask, SourceMask):
            yield _ContentSelectedSource(source, sky_mask, SKY, max_tile_bytes)
        elif foreground_mask is not None:
            yield _ContentSelectedSource(source, foreground_mask, FOREGROUND, max_tile_bytes)
        else:
            yield source
