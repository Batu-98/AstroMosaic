"""Horizon gap fill under the sky boundary of a Sky + Ground panel (S3)."""

from pathlib import Path

import numpy as np
import pytest
from astropy.io import fits

from astromosaic.core import Region
from astromosaic.core.job import JobContext
from astromosaic.core.masks import FOREGROUND, MASK_EDGE, SKY, SourceMask, bounded_grid
from astromosaic.io import open_panel
from astromosaic.pipeline.horizon_gap import GapFilledSource, fit_gap_model

WIDTH, HEIGHT, RIDGE, BAND, NOISE = 480, 320, 200, 16, 5.0
BUDGET = 64 * 1024**2


def _truth() -> np.ndarray:
    y, x = np.mgrid[0:HEIGHT, 0:WIDTH].astype(np.float64)
    return np.asarray(1000.0 + 0.5 * y + 0.2 * x)


def _mask(ridge: int | None = RIDGE) -> SourceMask:
    columns, rows = bounded_grid((WIDTH, HEIGHT), MASK_EDGE)
    labels = np.full((rows, columns), FOREGROUND, dtype=np.uint8)
    if ridge is None:
        labels[:] = SKY
    else:
        labels[: ridge * rows // HEIGHT] = SKY
    return SourceMask((WIDTH, HEIGHT), labels.tobytes())


def _write(tmp_path: Path, image: np.ndarray) -> Path:
    path = tmp_path / "panel.fits"
    fits.writeto(path, image.astype(np.float32), overwrite=True)
    return path


def _noisy(seed: int = 1) -> np.ndarray:
    return _truth() + np.random.default_rng(seed).normal(0, NOISE, (HEIGHT, WIDTH))


def _read(path: Path, mask: SourceMask, tiles: int = 1) -> tuple[np.ndarray, bool]:
    with open_panel(path, max_tile_bytes=BUDGET) as raw:
        model = fit_gap_model(raw, mask, BAND, BUDGET, JobContext())
        assert model is not None
        source = GapFilledSource(raw, mask, model, BAND, BUDGET)
        out = np.full((HEIGHT, WIDTH), np.nan)
        step = max(HEIGHT, WIDTH) // tiles
        for top in range(0, HEIGHT, step):
            for left in range(0, WIDTH, step):
                region = Region(left, top, min(step, WIDTH - left), min(step, HEIGHT - top))
                tile = source.read_tile(region)
                out[region.slices] = np.where(tile.valid, tile.pixels, np.nan)
        return out, model.fallback


def test_fill_continues_the_sky_gradient_within_noise(tmp_path: Path) -> None:
    image, fallback = _read(_write(tmp_path, _noisy()), _mask())
    band = image[RIDGE : RIDGE + BAND]
    assert not fallback and np.isfinite(band).all()
    error = band - _truth()[RIDGE : RIDGE + BAND]
    assert abs(error.mean()) < NOISE and abs(error.std() / NOISE - 1) < 0.2
    assert np.isnan(image[RIDGE + BAND :]).all() and np.isfinite(image[:RIDGE]).all()


def test_stars_do_not_pull_the_fit(tmp_path: Path) -> None:
    rng = np.random.default_rng(3)
    image = _noisy()
    for _ in range(50):
        y, x = int(rng.integers(RIDGE - 60, RIDGE - 4)), int(rng.integers(8, WIDTH - 8))
        image[y - 1 : y + 2, x - 1 : x + 2] += 8000.0
    filled, _ = _read(_write(tmp_path, image), _mask())
    error = filled[RIDGE : RIDGE + BAND] - _truth()[RIDGE : RIDGE + BAND]
    assert abs(error.mean()) < 0.5 * NOISE


def test_fill_is_identical_for_any_tiling(tmp_path: Path) -> None:
    path = _write(tmp_path, _noisy())
    whole, _ = _read(path, _mask(), tiles=1)
    tiled, _ = _read(path, _mask(), tiles=5)
    assert np.array_equal(whole, tiled, equal_nan=True)


def test_starless_strip_falls_back_to_the_nearest_row_and_says_so(tmp_path: Path) -> None:
    # Sky only in a thin corner: too few star-free samples to fit a surface.
    columns, rows = bounded_grid((WIDTH, HEIGHT), MASK_EDGE)
    labels = np.full((rows, columns), FOREGROUND, dtype=np.uint8)
    labels[:3, :60] = SKY
    image, fallback = _read(
        _write(tmp_path, _noisy()), SourceMask((WIDTH, HEIGHT), labels.tobytes())
    )
    corner = image[4 : 4 + BAND - 1, :70]
    assert fallback and np.isfinite(corner).all()
    assert np.array_equal(corner, np.broadcast_to(image[3, :70], corner.shape))
    assert np.isnan(image[4 : 4 + BAND, 100:]).all()


def test_zero_residual_strip_fits_instead_of_falling_back(tmp_path: Path) -> None:
    # A zero-valued (black-clipped) sky has zero residual spread once the stars are clipped.
    image = np.zeros((HEIGHT, WIDTH))
    rng = np.random.default_rng(5)
    for _ in range(20):
        y, x = int(rng.integers(RIDGE - 60, RIDGE - 4)), int(rng.integers(8, WIDTH - 8))
        image[y - 1 : y + 2, x - 1 : x + 2] = 8000.0
    filled, fallback = _read(_write(tmp_path, image), _mask())
    assert not fallback
    band = filled[RIDGE : RIDGE + BAND]
    assert np.isfinite(band).all() and np.abs(band).max() < 1e-6


def test_fit_refuses_samples_beyond_the_byte_budget(tmp_path: Path) -> None:
    with open_panel(_write(tmp_path, _noisy()), max_tile_bytes=BUDGET) as raw:
        with pytest.raises(ValueError, match="gap fit samples"):
            fit_gap_model(raw, _mask(), BAND, 64 * 1024, JobContext())


def test_sideways_and_fallback_fills_are_identical_for_any_tiling(tmp_path: Path) -> None:
    columns, rows = bounded_grid((WIDTH, HEIGHT), MASK_EDGE)
    corner = np.full((rows, columns), FOREGROUND, dtype=np.uint8)
    corner[:3, :60] = SKY
    path = _write(tmp_path, _noisy())
    for mask in (_block_mask(240, 320), SourceMask((WIDTH, HEIGHT), corner.tobytes())):
        whole, _ = _read(path, mask, tiles=1)
        for tiles in (5, 7):
            tiled, _ = _read(path, mask, tiles=tiles)
            assert np.array_equal(whole, tiled, equal_nan=True)


def test_panel_without_ground_gets_no_model(tmp_path: Path) -> None:
    with open_panel(_write(tmp_path, _noisy()), max_tile_bytes=BUDGET) as raw:
        assert fit_gap_model(raw, _mask(ridge=None), BAND, BUDGET, JobContext()) is None


def test_plain_source_has_no_fill_and_a_distinct_cache_provenance(tmp_path: Path) -> None:
    with open_panel(_write(tmp_path, _noisy()), max_tile_bytes=BUDGET) as raw:
        model = fit_gap_model(raw, _mask(), BAND, BUDGET, JobContext())
        source = GapFilledSource(raw, _mask(), model, BAND, BUDGET)
        plain = source.plain
        region = Region(0, 0, WIDTH, HEIGHT)
        assert not plain.read_tile(region).valid[RIDGE:].any()
        assert source.read_tile(region).valid[RIDGE : RIDGE + BAND].all()
        assert f"horizon-gap-v2-{BAND}" in source.descriptor.mask_provenance
        assert not any("horizon-gap" in item for item in plain.descriptor.mask_provenance)


def test_width_beyond_the_frame_is_clipped(tmp_path: Path) -> None:
    mask = _mask(ridge=HEIGHT - 4)
    with open_panel(_write(tmp_path, _noisy()), max_tile_bytes=BUDGET) as raw:
        model = fit_gap_model(raw, mask, BAND, BUDGET, JobContext())
        tile = GapFilledSource(raw, mask, model, BAND, BUDGET).read_tile(
            Region(0, 0, WIDTH, HEIGHT)
        )
    assert tile.valid.all()


def _block_mask(left: int, right: int, top: int = RIDGE) -> SourceMask:
    """Ground in a block of columns from ``top`` down (a trunk); sky elsewhere."""
    columns, rows = bounded_grid((WIDTH, HEIGHT), MASK_EDGE)
    labels = np.full((rows, columns), SKY, dtype=np.uint8)
    labels[top * rows // HEIGHT :, left * columns // WIDTH : right * columns // WIDTH] = FOREGROUND
    return SourceMask((WIDTH, HEIGHT), labels.tobytes())


def _filled(tmp_path: Path, image: np.ndarray, mask: SourceMask) -> np.ndarray:
    with open_panel(_write(tmp_path, image), max_tile_bytes=BUDGET) as raw:
        model = fit_gap_model(raw, mask, BAND, BUDGET, JobContext())
        tile = GapFilledSource(raw, mask, model, BAND, BUDGET).read_tile(
            Region(0, 0, WIDTH, HEIGHT)
        )
    return np.where(tile.valid, tile.pixels, np.nan)


def test_fill_reaches_sideways_into_a_trunk(tmp_path: Path) -> None:
    mask = _block_mask(240, 320)
    image = _filled(tmp_path, _noisy(), mask)
    side = image[RIDGE + 40 : RIDGE + 100, 240 : 240 + BAND - 2]
    assert np.isfinite(side).all()
    error = side - _truth()[RIDGE + 40 : RIDGE + 100, 240 : 240 + BAND - 2]
    assert abs(error.mean()) < NOISE
    assert np.isnan(image[RIDGE + 40 : RIDGE + 100, 240 + 2 * BAND : 320 - 2 * BAND]).all()


def test_fill_follows_the_local_sky_level_beside_it(tmp_path: Path) -> None:
    step = np.where(np.arange(WIDTH) < 150, 60.0, 0.0)[None, :]
    image = _noisy() + step
    filled = _filled(tmp_path, image, _mask())
    for columns in (slice(100, 140), slice(160, 200)):
        band = filled[RIDGE + 2 : RIDGE + 8, columns]
        reference = (_truth() + step)[RIDGE + 2 : RIDGE + 8, columns]
        assert abs((band - reference).mean()) < 0.5 * NOISE + 4.0
