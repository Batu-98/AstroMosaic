"""Check OpenCV visual sampling against the float64 bilinear reference."""

import numpy as np
import pytest

from astromosaic import resampling
from astromosaic.core import Region, Tile
from astromosaic.resampling import (
    sample,
    sample_panel,
    sample_parts,
    sample_visual,
    source_window,
)

# OpenCV rounds positions to 1/32 source pixel, a shift of at most 1/64 per axis.
_POSITION_ERROR = 1 / 64


def _tile(channels: int) -> Tile:
    rng = np.random.default_rng(7)
    height, width = 90, 120
    y, x = np.indices((height, width), dtype=np.float64)
    planes = [0.3 * x - 0.2 * y + 40 * np.sin(x / 9 + c) * np.cos(y / 7) for c in range(channels)]
    pixels = np.stack(planes, axis=-1).astype(np.float32)
    valid = rng.random((height, width)) > 0.03
    valid[30:40, 50:65] = False
    pixels[~valid] = np.nan  # payloads under the mask must not leak into samples
    return Tile(Region(0, 0, width, height), pixels if channels > 1 else pixels[..., 0], valid)


def _points() -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    rng = np.random.default_rng(3)
    count = 50_000
    x, y = rng.uniform(-2, 121, count), rng.uniform(-2, 91, count)
    x[:200], y[:200] = np.round(x[:200]), np.round(y[:200])  # exact pixel centers
    return x, y, np.ones(count, dtype=bool)


@pytest.mark.parametrize("channels", [1, 3])
def test_visual_samples_match_reference_within_position_rounding(channels: int) -> None:
    x, y, usable = _points()
    window = source_window(x, y, usable, 120, 90)
    assert window is not None
    reference = _tile(channels)
    expected_indices, expected = sample(
        Tile(reference.region, reference.pixels.copy(), reference.valid), window
    )
    visual = sample_visual(reference, window)
    assert visual is not None
    indices, values = visual
    assert values.dtype == np.float32
    assert values.shape == (indices.size,) if channels == 1 else (indices.size, channels)
    assert np.all(np.isfinite(values))

    # Rounding can only drop a neighbor's weight, so visual coverage contains the reference.
    assert np.isin(expected_indices, indices).all()
    extra = np.setdiff1d(indices, expected_indices)
    sx, sy = window.coordinates[1], window.coordinates[0]
    position = np.flatnonzero(np.isin(window.indices, extra))
    near_grid = np.minimum(
        np.abs(sx[position] - np.rint(sx[position])), np.abs(sy[position] - np.rint(sy[position]))
    )
    assert np.all(near_grid <= _POSITION_ERROR + 1e-6)

    common = np.isin(indices, expected_indices)
    # Largest gradient of the test pattern is about 0.3 + 40 / 7 per pixel and axis.
    bound = 2 * 6.1 * _POSITION_ERROR + 1e-4
    difference = np.abs(values[common] - expected).max()
    assert 0 < difference <= bound


def test_visual_sampling_does_not_change_the_tile_and_falls_back(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tile = _tile(3)
    before = tile.pixels.copy()
    x, y, usable = _points()
    window = source_window(x, y, usable, 120, 90)
    assert window is not None
    sample_visual(tile, window)
    np.testing.assert_array_equal(tile.pixels, before)

    wide = type(window)(Region(0, 0, 40_000, 2), window.indices[:4], window.coordinates[:, :4])
    assert sample_visual(tile, wide) is None

    reference_indices, reference = sample(Tile(window.region, before.copy(), tile.valid), window)
    _, scientific = sample_panel(Tile(window.region, before.copy(), tile.valid), window)
    np.testing.assert_array_equal(scientific, reference)
    # Windows OpenCV cannot take use the float64 reference on the visual path too.
    monkeypatch.setattr(resampling, "sample_visual", lambda *_args: None)
    fallback_indices, fallback = sample_panel(
        Tile(window.region, before.copy(), tile.valid), window, visual=True
    )
    np.testing.assert_array_equal(fallback_indices, reference_indices)
    np.testing.assert_array_equal(fallback, reference)


def test_sampling_in_parts_equals_sampling_at_once() -> None:
    rng = np.random.default_rng(5)
    pixels = rng.normal(1.0, 0.2, (60, 70, 3)).astype(np.float32)
    valid = rng.random((60, 70)) > 0.02
    x, y = rng.uniform(-2, 71, 4000), rng.uniform(-2, 61, 4000)
    window = source_window(x, y, np.ones(4000, dtype=np.bool_), 70, 60)
    assert window is not None
    region = window.region
    tile = Tile(region, pixels[region.slices], valid[region.slices])
    for visual in (False, True):
        whole = sample_panel(Tile(region, tile.pixels.copy(), tile.valid), window, visual=visual)
        parts = list(
            sample_parts(
                Tile(region, tile.pixels.copy(), tile.valid), window, visual=visual, size=333
            )
        )
        assert len(parts) == -(-(window.indices.size) // 333)
        assert np.array_equal(np.concatenate([indices for indices, _ in parts]), whole[0])
        assert np.array_equal(np.concatenate([values for _, values in parts]), whole[1])
