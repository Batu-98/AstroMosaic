"""The full-resolution pixels of one preview panel, described so another process can read them.

The preview worker opens the panels of a render and closes them again. The desktop viewer
needs native pixels long after that, a page at a time, in close views. ``NativePixels`` names
the file, the way it was opened, the finished content of its mask and the photo decode, and
opens the file only while it reads a region, so the user's originals never stay open.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path
from typing import ClassVar

import numpy as np
from numpy.typing import NDArray

from astromosaic.core import Region, SourceFingerprint
from astromosaic.core.masks import SourceMask
from astromosaic.core.raw import RawWhiteBalance
from astromosaic.io import PanelSource, SharedReads, SkyMask, open_panel, select_content
from astromosaic.pipeline.edge_refine import EdgeRefiner
from astromosaic.pipeline.enhancement import EnhancedRaster
from astromosaic.pipeline.horizon_gap import GapFilledSource, GapModel
from astromosaic.pipeline.panel_content import PanelContent, open_fill_map, open_label_map
from astromosaic.pipeline.photo_color import PhotoColor, PhotoTileSource


@dataclass(frozen=True, slots=True, eq=False)
class MaskedView:
    """The finished sky or ground selection of a Sky + Ground panel, by its cache folders."""

    mask: SourceMask
    label: int  # SKY or FOREGROUND
    refiner: EdgeRefiner | None
    labels: Path | None
    model: GapModel | None = None
    band_px: int = 0
    fill: Path | None = None

    @classmethod
    def of(
        cls,
        mask: SourceMask,
        label: int,
        refiner: EdgeRefiner | None,
        content: PanelContent,
        model: GapModel | None = None,
        band_px: int = 0,
    ) -> MaskedView | None:
        """The view, or None when a part of the content must be computed for every tile."""
        filled = model is not None and band_px > 0
        if (refiner is not None and content.labels is None) or (filled and content.fill is None):
            return None
        return cls(
            mask,
            label,
            refiner,
            content.labels.folder if content.labels is not None else None,
            model if filled else None,
            band_px if filled else 0,
            content.fill.folder if filled and content.fill is not None else None,
        )

    def wrap(self, source: PanelSource, max_tile_bytes: int) -> PanelSource:
        size = self.mask.source_size
        labels = open_label_map(self.labels, size) if self.labels is not None else None
        reads = SharedReads(source, self.mask, self.refiner, labels)
        if self.fill is None:
            return select_content(
                source, self.mask, self.label, max_tile_bytes, self.refiner, reads
            )
        return GapFilledSource(
            source, self.mask, self.model, self.band_px, max_tile_bytes, self.refiner, reads,
            fill=open_fill_map(self.fill, size[1]),
        )


@dataclass(frozen=True, slots=True, eq=False)
class NativePixels:
    """Reads the pixels a render of the same project samples, as level pixels of factor 1."""

    factor: ClassVar[int] = 1

    path: Path
    fingerprint: SourceFingerprint
    size: tuple[int, int]  # width, height
    channels: int
    keep_icc: bool = False
    enhanced: EnhancedRaster | None = None
    raw_white_balance: RawWhiteBalance | None = None
    sky_mask: SkyMask | None = None
    foreground_mask: SourceMask | None = None
    view: MaskedView | None = None
    color: PhotoColor | None = None

    def with_color(self, source: PanelSource) -> NativePixels:
        """The same pixels with the photo decode of ``source``, when it has one."""
        color = source.color if isinstance(source, PhotoTileSource) else None
        return replace(self, color=color)

    def read(self, region: Region) -> tuple[NDArray[np.float32], NDArray[np.bool_]]:
        """Pixels and validity of a region inside the panel. Safe on any thread.

        An ``OSError`` means that the file or its stored content is gone or has changed.
        """
        limit = 2**40  # the caller bounds the region
        with open_panel(
            self.path,
            max_tile_bytes=limit,
            sky_mask=self.sky_mask,
            foreground_mask=self.foreground_mask,
            keep_icc=self.keep_icc,
            enhancement=self.enhanced.wrap if self.enhanced is not None else None,
            raw_white_balance=self.raw_white_balance,
        ) as opened:
            if opened.descriptor.fingerprint != self.fingerprint:
                raise OSError(f"{self.path.name} changed after the preview was made.")
            source = opened if self.view is None else self.view.wrap(opened, limit)
            if self.color is not None:
                source = PhotoTileSource(source, self.color, limit)
            tile = source.read_tile(region)
        return np.asarray(tile.pixels, dtype=np.float32), tile.valid

