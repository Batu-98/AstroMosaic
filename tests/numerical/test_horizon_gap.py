"""Horizon gap fill under the sky boundary of a Sky + Ground panel (S3)."""

from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
import pytest
from astropy.io import fits
from astropy.io.fits import Header

from astromosaic.core import PanelDescriptor, Region, SourceFingerprint, Tile
from astromosaic.core.job import JobContext
from astromosaic.core.masks import FOREGROUND, MASK_EDGE, SKY, SourceMask, bounded_grid
from astromosaic.io import PanelSource, SharedReads, open_panel
from astromosaic.io.decode_cache import DecodeCache, _group_strip_rows, _strip_rows
from astromosaic.pipeline.edge_refine import EdgeRefiner
from astromosaic.pipeline.horizon_gap import GapFilledSource, fit_gap_model
from astromosaic.pipeline.photo_color import PhotoColor, PhotoTileSource

if TYPE_CHECKING:
    from astromosaic.io.tiff_metadata import TiffPhotoMetadata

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


def test_a_tile_without_sky_samples_does_not_stop_the_fit(tmp_path: Path) -> None:
    # The boundary passes the second 256 px tile, but no pixel above it is valid there.
    image = _noisy()
    image[:, 256:] = np.nan
    with open_panel(_write(tmp_path, image), max_tile_bytes=BUDGET) as raw:
        model = fit_gap_model(raw, _mask(), BAND, BUDGET, JobContext())
    assert model is not None and not model.fallback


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
        assert f"horizon-gap-v4-{BAND}" in source.descriptor.mask_provenance
        assert not any("horizon-gap" in item for item in plain.descriptor.mask_provenance)


def test_width_beyond_the_frame_is_clipped(tmp_path: Path) -> None:
    mask = _mask(ridge=HEIGHT - 4)
    with open_panel(_write(tmp_path, _noisy()), max_tile_bytes=BUDGET) as raw:
        model = fit_gap_model(raw, mask, BAND, BUDGET, JobContext())
        tile = GapFilledSource(raw, mask, model, BAND, BUDGET).read_tile(
            Region(0, 0, WIDTH, HEIGHT)
        )
    assert tile.valid.all()


def test_the_ridge_blur_beside_the_ground_does_not_reach_the_sky(tmp_path: Path) -> None:
    image = _noisy()
    image[RIDGE:] -= 800.0
    image[RIDGE - 2 : RIDGE] -= 400.0  # the lens mixes the dark ridge into the last sky rows
    filled = _filled(tmp_path, image, _mask())
    rows = slice(RIDGE - 3, RIDGE + BAND)
    assert np.isfinite(filled[rows]).all()
    assert abs((filled[RIDGE - 2 : RIDGE] - _truth()[RIDGE - 2 : RIDGE]).mean()) < NOISE


def test_a_strip_of_sky_too_thin_to_trim_stays_covered(tmp_path: Path) -> None:
    from astromosaic.pipeline.horizon_gap import _trimmed

    sky = np.zeros((60, 60), dtype=np.bool_)
    sky[:20] = True
    sky[40:44, 10:30] = True
    kept = _trimmed(sky, ~sky)
    assert not kept[17:20].any() and kept[:17].all()
    assert np.array_equal(kept[40:44], sky[40:44])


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


def test_cached_levels_of_a_refined_fill_do_not_depend_on_the_strip_size(
    tmp_path: Path,
) -> None:
    from astromosaic.io.decode_cache import DecodeCache, _strip_rows
    from astromosaic.pipeline.edge_refine import EdgeRefiner

    image = _noisy()
    image[RIDGE:] -= 800.0  # dark ground, so a strip's median depends on where it lies
    image[RIDGE - 12 : RIDGE + 12, 100:160] = np.nan  # unusable guide pixels at the boundary
    path = _write(tmp_path, image)
    mask = _mask()
    with open_panel(path, max_tile_bytes=BUDGET) as raw:
        model = fit_gap_model(raw, mask, BAND, BUDGET, JobContext())
        refiner = EdgeRefiner.for_panel(raw, mask, JobContext())
        assert model is not None and refiner is not None
        source = GapFilledSource(raw, mask, model, BAND, BUDGET, refiner)
        tall = _strip_rows(source, WIDTH, HEIGHT, BUDGET)
        assert tall >= min(HEIGHT, 2 * 2 * (refiner.halo + BAND))  # halo at most a third
        small = 2 * source.tile_bytes(Region(0, 0, WIDTH, 2 * refiner.halo))
        with DecodeCache(tmp_path / "a").open(source, path, "x", build_bytes=small) as a:
            with DecodeCache(tmp_path / "b").open(source, path, "x", build_bytes=BUDGET) as b:
                assert len(a.levels) == len(b.levels) > 0
                for x, y in zip(a.levels, b.levels, strict=True):
                    np.testing.assert_array_equal(x.valid, y.valid)
                    np.testing.assert_array_equal(x.pixels, y.pixels)


def test_coarse_view_reads_the_saved_sky_cells_without_a_halo(tmp_path: Path) -> None:
    from astromosaic.pipeline.edge_refine import EdgeRefiner

    path = _write(tmp_path, _noisy())
    mask = _mask()
    with open_panel(path, max_tile_bytes=BUDGET) as raw:
        model = fit_gap_model(raw, mask, BAND, BUDGET, JobContext())
        refiner = EdgeRefiner.for_panel(raw, mask, JobContext())
        source = GapFilledSource(raw, mask, model, BAND, BUDGET, refiner)
        coarse = source.coarse
        cutout = Region(100, RIDGE - 10, 11, 20)  # a star cutout across the boundary
        assert coarse.tile_bytes(cutout) < source.tile_bytes(cutout) // 10
        tile = coarse.read_tile(cutout)
        expected = mask.read_labels(cutout) == SKY
        np.testing.assert_array_equal(tile.valid, expected)
        whole = raw.read_tile(cutout)
        np.testing.assert_array_equal(tile.pixels[expected], whole.pixels[expected])
        assert np.isnan(tile.pixels[~expected]).all()


class _CountingSource:
    def __init__(self, inner: PanelSource) -> None:
        self._inner = inner
        self.reads = 0

    @property
    def descriptor(self) -> PanelDescriptor:
        return self._inner.descriptor

    @property
    def header(self) -> Header:
        return self._inner.header

    @property
    def sky_mask_fingerprint(self) -> SourceFingerprint | str | None:
        return self._inner.sky_mask_fingerprint

    @property
    def photo_metadata(self) -> "TiffPhotoMetadata | None":
        return self._inner.photo_metadata

    def tile_bytes(self, region: Region) -> int:
        return self._inner.tile_bytes(region)

    def read_tile(self, region: Region, *, halo: int = 0) -> Tile:
        self.reads += 1
        return self._inner.read_tile(region, halo=halo)


def test_shared_window_serves_inner_reads_without_the_file(tmp_path: Path) -> None:
    mask = _mask()
    with open_panel(_write(tmp_path, _noisy()), max_tile_bytes=BUDGET) as raw:
        refiner = EdgeRefiner.for_panel(raw, mask, JobContext())
        assert refiner is not None
        proxy = _CountingSource(raw)
        reads = SharedReads(proxy, mask, refiner)
        outer = Region(20, 40, 300, 220)
        inner = Region(50, 150, 120, 90)  # straddles the ridge: both labels
        with reads.window():
            first_tile, first_labels = reads.read(outer)
            assert proxy.reads == 1
            second_tile, second_labels = reads.read(inner)
            assert proxy.reads == 1
            rows = slice(inner.y - outer.y, inner.y - outer.y + inner.height)
            columns = slice(inner.x - outer.x, inner.x - outer.x + inner.width)
            np.testing.assert_array_equal(second_tile.pixels, first_tile.pixels[rows, columns])
            np.testing.assert_array_equal(second_tile.valid, first_tile.valid[rows, columns])
            np.testing.assert_array_equal(second_labels, first_labels[rows, columns])
            assert not second_tile.pixels.flags.writeable
            assert not second_tile.valid.flags.writeable
            assert not second_labels.flags.writeable
            reads.read(inner, fresh=True)
            assert proxy.reads == 2
        reads.read(inner)
        assert proxy.reads == 3


def test_single_pass_matches_separate_builds(tmp_path: Path) -> None:
    image = _noisy()
    image[RIDGE:] -= 800.0
    image[RIDGE - 12 : RIDGE + 12, 100:160] = np.nan
    path = _write(tmp_path, image)
    mask = _mask()
    with open_panel(path, max_tile_bytes=BUDGET) as raw:
        model = fit_gap_model(raw, mask, BAND, BUDGET, JobContext())
        refiner = EdgeRefiner.for_panel(raw, mask, JobContext())
        assert model is not None and refiner is not None
        source = GapFilledSource(raw, mask, model, BAND, BUDGET, refiner)
        small = 2 * source.tile_bytes(Region(0, 0, WIDTH, 2 * refiner.halo))
        cache_a = DecodeCache(tmp_path / "a")
        keys = cache_a.ensure_group(
            [(source, "a"), (source.plain, "b"), (source.ground, "c")],
            path,
            build_bytes=small,
        )
        assert len(set(keys)) == 3 and all(cache_a.is_complete(key) for key in keys)
        cache_b = DecodeCache(tmp_path / "b")
        views_b: list[tuple[PanelSource, str]] = [
            (GapFilledSource(raw, mask, model, BAND, BUDGET, refiner), "a"),
            (GapFilledSource(raw, mask, model, BAND, BUDGET, refiner).plain, "b"),
            (GapFilledSource(raw, mask, model, BAND, BUDGET, refiner).ground, "c"),
        ]
        views_a: list[tuple[PanelSource, str]] = [
            (source, "a"),
            (source.plain, "b"),
            (source.ground, "c"),
        ]
        for (view_a, settings_a), (view_b, settings_b) in zip(views_a, views_b, strict=True):
            with (
                cache_a.open(view_a, path, settings_a, build_bytes=small) as a,
                cache_b.open(view_b, path, settings_b, build_bytes=small) as b,
            ):
                assert len(a.levels) == len(b.levels) > 0
                for x, y in zip(a.levels, b.levels, strict=True):
                    np.testing.assert_array_equal(x.valid, y.valid)
                    np.testing.assert_array_equal(x.pixels, y.pixels)


def test_single_pass_reads_the_file_once_per_strip(tmp_path: Path) -> None:
    image = _noisy()
    image[RIDGE:] -= 800.0
    image[RIDGE - 12 : RIDGE + 12, 100:160] = np.nan
    path = _write(tmp_path, image)
    mask = _mask()
    with open_panel(path, max_tile_bytes=BUDGET) as raw:
        model = fit_gap_model(raw, mask, BAND, BUDGET, JobContext())
        refiner = EdgeRefiner.for_panel(raw, mask, JobContext())
        assert model is not None and refiner is not None
        proxy = _CountingSource(raw)
        source = GapFilledSource(proxy, mask, model, BAND, BUDGET, refiner)
        small = 2 * source.tile_bytes(Region(0, 0, WIDTH, 2 * refiner.halo))
        rows = _strip_rows(source, WIDTH, HEIGHT, small)
        rows = max(2, rows - rows % 2)
        expected_strips = len(range(0, HEIGHT, rows))
        assert expected_strips > 1
        cache = DecodeCache(tmp_path / "cache")
        keys = cache.ensure_group(
            [(source, "a"), (source.plain, "b"), (source.ground, "c")],
            path,
            build_bytes=small,
        )
        assert len(set(keys)) == 3 and all(cache.is_complete(key) for key in keys)
        assert proxy.reads == expected_strips


def test_photo_wrapped_views_share_one_read_per_strip(tmp_path: Path) -> None:
    image = _noisy()
    image[RIDGE:] -= 800.0
    image[RIDGE - 12 : RIDGE + 12, 100:160] = np.nan
    path = _write(tmp_path, image)
    mask = _mask()
    with open_panel(path, max_tile_bytes=BUDGET) as raw:
        model = fit_gap_model(raw, mask, BAND, BUDGET, JobContext())
        refiner = EdgeRefiner.for_panel(raw, mask, JobContext())
        assert model is not None and refiner is not None
        proxy = _CountingSource(raw)
        source = GapFilledSource(proxy, mask, model, BAND, BUDGET, refiner)
        color = PhotoColor("srgb", "embedded")
        views = [
            PhotoTileSource(source, color, BUDGET),
            PhotoTileSource(source.plain, color, BUDGET),
            PhotoTileSource(source.ground, color, BUDGET),
        ]
        small = 2 * views[0].tile_bytes(Region(0, 0, WIDTH, 2 * refiner.halo))
        rows = _group_strip_rows(views, WIDTH, HEIGHT, small)
        rows = max(2, rows - rows % 2)
        expected_strips = len(range(0, HEIGHT, rows))
        assert expected_strips > 1
        cache = DecodeCache(tmp_path / "cache")
        keys = cache.ensure_group(
            [(views[0], "a"), (views[1], "b"), (views[2], "c")],
            path,
            build_bytes=small,
        )
        assert len(set(keys)) == 3 and all(cache.is_complete(key) for key in keys)
        assert proxy.reads == expected_strips


class _HaloCost:
    """``tile_bytes`` of a source that reads ``margin`` rows above and below each strip."""

    def __init__(self, margin: int) -> None:
        self.margin = margin

    def tile_bytes(self, region: Region) -> int:
        return 10 * region.width * (region.height + 2 * self.margin)


def test_group_strips_follow_the_widest_halo() -> None:
    wide, narrow = _HaloCost(300), _HaloCost(20)
    width, height = 1000, 5000
    group = _group_strip_rows([narrow, wide], width, height, 10**9)  # type: ignore[list-item]
    assert group == _strip_rows(wide, width, height, 10**9) == 4 * 300  # type: ignore[arg-type]
    assert _strip_rows(narrow, width, height, 10**9) == 256  # type: ignore[arg-type]
    assert _group_strip_rows([wide, narrow], width, height, 10**9) == group  # type: ignore[list-item]
    # A budget below the wide view's wish shrinks the strip until both fit.
    budget = 10 * width * (600 + 2 * 300)
    assert _group_strip_rows([narrow, wide], width, height, budget) == 600  # type: ignore[list-item]


def test_a_speck_of_sky_inside_the_ground_does_not_color_the_fill(tmp_path: Path) -> None:
    # A few dark sky pixels between branches, too far from the open sky to share its samples.
    columns, rows = bounded_grid((WIDTH, HEIGHT), MASK_EDGE)
    labels = np.full((rows, columns), FOREGROUND, dtype=np.uint8)
    labels[: RIDGE * rows // HEIGHT] = SKY
    row, column = (RIDGE + 60) * rows // HEIGHT, 240 * columns // WIDTH
    labels[row : row + 2, column : column + 2] = SKY
    image = _noisy()
    around = np.s_[RIDGE + 50 : RIDGE + 75, 230:255]
    image[around] = _truth()[around] - 4 * NOISE
    image, _ = _read(_write(tmp_path, image), SourceMask((WIDTH, HEIGHT), labels.tobytes()))
    beside = np.s_[RIDGE + 57 : RIDGE + 66, 244:252]
    assert np.isfinite(image[beside]).all()
    assert abs((image[beside] - _truth()[beside]).mean()) < 1.5 * NOISE
