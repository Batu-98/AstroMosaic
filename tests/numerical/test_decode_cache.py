"""Check the decode cache and its pyramid on synthetic panels."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from astropy.io.fits import Header

from astromosaic.core import PanelDescriptor, Region, SourceFingerprint, Tile
from astromosaic.core.job import JobContext, MosaicCancelled
from astromosaic.io.decode_cache import DecodeCache, cache_key


class FakeSource:
    def __init__(self, pixels: np.ndarray, valid: np.ndarray, modified_ns: int = 1) -> None:
        self.pixels = pixels.astype(np.float32)
        self.valid = valid
        self.reads = 0
        height, width = valid.shape
        self.descriptor = PanelDescriptor(
            fingerprint=SourceFingerprint(123, modified_ns),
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
        self.sky_mask_fingerprint = None
        self.photo_metadata = None

    def tile_bytes(self, region: Region) -> int:
        return 16 * region.width * region.height

    def read_tile(self, region: Region, *, halo: int = 0) -> Tile:
        self.reads += 1
        rows, columns = region.slices
        pixels = self.pixels[rows, columns].copy()
        valid = self.valid[rows, columns].copy()
        pixels[~valid] = np.nan
        return Tile(region, pixels, valid)


def _rgb_source(width: int = 37, height: int = 23) -> FakeSource:
    rng = np.random.default_rng(4)
    pixels = rng.normal(0.2, 0.5, (height, width, 3))  # includes negative and above-one values
    valid = rng.random((height, width)) > 0.1
    return FakeSource(pixels, valid)


def test_level0_matches_source_and_decodes_once(tmp_path: Path) -> None:
    source = _rgb_source()
    cache = DecodeCache(tmp_path / "cache")

    with cache.open(source, tmp_path / "a.tif", "srgb", build_bytes=16 * 37 * 5) as cached:
        reads = source.reads
        region = Region(3, 4, 20, 11)
        tile = cached.read_tile(region)
        expected = source.read_tile(region)
    assert reads == 5  # 23 rows in strips of 5 rows or fewer
    np.testing.assert_array_equal(tile.valid, expected.valid)
    np.testing.assert_array_equal(tile.pixels, expected.pixels)  # NaN positions match too
    assert tile.pixels.dtype == np.float32

    source.reads = 0
    with cache.open(source, tmp_path / "a.tif", "srgb") as cached:
        cached.read_tile(Region(0, 0, 37, 23), halo=2)
    assert source.reads == 0


def test_pyramid_averages_only_valid_samples(tmp_path: Path) -> None:
    pixels = np.arange(20, dtype=np.float32).reshape(4, 5)
    valid = np.ones((4, 5), dtype=bool)
    valid[0, 0] = False
    valid[2:4, 2:4] = False
    source = FakeSource(pixels, valid)

    with DecodeCache(tmp_path).open(source, tmp_path / "m.fits", "linear") as cached:
        level = cached.levels[1]
        assert level.factor == 2 and (level.height, level.width) == (2, 3)
        reduced = level.read(Region(0, 0, 3, 2))
        assert [lvl.factor for lvl in cached.levels] == [1, 2, 4]
        assert cached.level_for(3.0).factor == 2

    assert reduced.pixels[0, 0] == pytest.approx((1 + 5 + 6) / 3)
    assert reduced.pixels[0, 2] == pytest.approx((4 + 9) / 2)  # odd right column
    assert not reduced.valid[1, 1] and np.isnan(reduced.pixels[1, 1])
    assert reduced.valid.sum() == 5


def test_key_changes_with_fingerprint_and_settings(tmp_path: Path) -> None:
    source = _rgb_source()
    path = tmp_path / "a.tif"
    key = cache_key(path, source.descriptor, "srgb")
    changed = replace(source.descriptor, fingerprint=SourceFingerprint(123, 2))

    assert cache_key(path, changed, "srgb") != key
    assert cache_key(path, source.descriptor, "assume-srgb") != key
    assert cache_key(tmp_path / "b.tif", source.descriptor, "srgb") != key


def test_cancelled_build_leaves_no_entry(tmp_path: Path) -> None:
    source = _rgb_source()
    cache = DecodeCache(tmp_path / "cache")
    calls = iter(range(100))
    context = JobContext(is_cancelled=lambda: next(calls) >= 2)

    with pytest.raises(MosaicCancelled):
        with cache.open(
            source, tmp_path / "a.tif", "srgb", build_bytes=16 * 37 * 5, context=context
        ):
            pass

    assert list((tmp_path / "cache").iterdir()) == []
    assert not cache.is_complete(cache_key(tmp_path / "a.tif", source.descriptor, "srgb"))
