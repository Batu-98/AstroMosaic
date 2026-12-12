"""Check the coarse view of content-selected and photo-decoded panel sources."""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np
from astropy.io.fits import Header
from numpy.typing import NDArray

from astromosaic.core import PanelDescriptor, Region, SourceFingerprint, Tile
from astromosaic.core.masks import FOREGROUND, MASK_EDGE, SKY, SourceMask, bounded_grid
from astromosaic.io import _ContentSelectedSource, select_content
from astromosaic.pipeline.photo_color import PhotoColor, PhotoTileSource

if TYPE_CHECKING:
    from astromosaic.io.tiff_metadata import TiffPhotoMetadata

WIDTH, HEIGHT, RIDGE = 64, 48, 30
BUDGET = 64 * 1024**2


class _FakeSource:
    def __init__(self, pixels: NDArray[np.float32], valid: NDArray[np.bool_]) -> None:
        self.pixels = pixels.astype(np.float32)
        self.valid = valid
        height, width = valid.shape
        self.descriptor = PanelDescriptor(
            fingerprint=SourceFingerprint(123, 1),
            width=width,
            height=height,
            channel_layout="rgb" if pixels.ndim == 3 else "mono",
            filter_name=None,
            unit=None,
            bitpix=-32,
            bscale=1.0,
            bzero=0.0,
            wcs_provenance=None,
            blank=None,
            mask_provenance=(),
        )
        self.header = Header()
        self.sky_mask_fingerprint: SourceFingerprint | str | None = None
        self.photo_metadata: TiffPhotoMetadata | None = None

    def tile_bytes(self, region: Region) -> int:
        return 16 * region.width * region.height

    def read_tile(self, region: Region, *, halo: int = 0) -> Tile:
        rows, columns = region.slices
        pixels = self.pixels[rows, columns].copy()
        valid = self.valid[rows, columns].copy()
        pixels[~valid] = np.nan
        return Tile(region, pixels, valid)


class _IdentityRefiner:
    halo = 3

    def refine(
        self,
        pixels: NDArray[np.floating],
        valid: NDArray[np.bool_],
        labels: NDArray[np.uint8],
    ) -> NDArray[np.uint8]:
        return labels


def _mask() -> SourceMask:
    columns, rows = bounded_grid((WIDTH, HEIGHT), MASK_EDGE)
    labels = np.full((rows, columns), FOREGROUND, dtype=np.uint8)
    labels[: RIDGE * rows // HEIGHT] = SKY
    return SourceMask((WIDTH, HEIGHT), labels.tobytes())


def _rgb_source() -> _FakeSource:
    pixels = np.full((HEIGHT, WIDTH, 3), 1000.0, dtype=np.float32)
    valid = np.ones((HEIGHT, WIDTH), dtype=bool)
    return _FakeSource(pixels, valid)


def test_select_content_coarse_view() -> None:
    source = _rgb_source()
    mask = _mask()

    unrefined = select_content(source, mask, SKY, BUDGET)
    assert isinstance(unrefined, _ContentSelectedSource)
    assert unrefined.coarse is unrefined

    refined = select_content(source, mask, SKY, BUDGET, _IdentityRefiner())
    assert isinstance(refined, _ContentSelectedSource)
    coarse = refined.coarse
    assert coarse is not refined

    region = Region(10, 20, 20, 20)
    expected_valid = mask.read_labels(region) == SKY
    assert expected_valid.any()
    assert not expected_valid.all()
    assert coarse.tile_bytes(region) < refined.tile_bytes(region)
    tile = coarse.read_tile(region)
    np.testing.assert_array_equal(tile.valid, expected_valid)


def test_photo_tile_source_coarse_view() -> None:
    source = _rgb_source()
    mask = _mask()
    color = PhotoColor("srgb", "embedded")

    refined = select_content(source, mask, SKY, BUDGET, _IdentityRefiner())
    refined_photo = PhotoTileSource(refined, color, BUDGET)
    coarse_photo = refined_photo.coarse
    assert isinstance(coarse_photo, PhotoTileSource)
    assert coarse_photo is not refined_photo

    plain_photo = PhotoTileSource(source, color, BUDGET)
    assert plain_photo.coarse is plain_photo
