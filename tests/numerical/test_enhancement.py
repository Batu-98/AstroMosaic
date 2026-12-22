"""Numerical tests for R9.2 RC Astro panel enhancement."""

from __future__ import annotations

import gc
import os
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Literal

import numpy as np
import pytest
import tifffile
from astropy.io.fits import Header
from numpy.typing import NDArray

from astromosaic.core import PanelDescriptor, Region, SourceFingerprint, Tile
from astromosaic.core.job import DEFAULT_JOB_CONTEXT, JobContext, MosaicCancelled
from astromosaic.core.masks import MASK_EDGE, SKY, SourceMask, bounded_grid
from astromosaic.external.rc_astro import RcAstroSetup, RunResult, probe
from astromosaic.io import select_content
from astromosaic.io.decode_cache import cache_key
from astromosaic.io.tiff_metadata import TiffPhotoMetadata
from astromosaic.pipeline.enhancement import (
    CACHE_ENV,
    LIMIT_ENV,
    PROVENANCE_PREFIX,
    BxtSettings,
    EnhancedPanelSource,
    EnhancementCache,
    EnhancementSettings,
    NxtSettings,
    ProductRunner,
    default_enhancement_cache,
    enhance_panel,
    entry_key,
    sky_weight,
    value_map,
)
from astromosaic.pipeline.mosaic import _decode_settings

FAKE_CLI = Path(__file__).parents[1] / "fixtures" / "fake_rc_astro.py"
SETUP = RcAstroSetup(
    executable=Path("rc-astro.exe"),
    schema_version=6,
    cli_version="2.7.0",
    activation_url=None,
    products={},
    devices=(),
    warnings=(),
)
ML: dict[str, float] = {"bxt": 5.0, "nxt": 3.1}


class _ArraySource:
    """In-memory panel source with a real PanelDescriptor for enhancement tests."""

    def __init__(
        self,
        pixels: NDArray[np.float32],
        valid: NDArray[np.bool_],
        *,
        size_bytes: int = 123,
        modified_ns: int = 456,
    ) -> None:
        self.pixels = pixels.astype(np.float32, copy=True)
        self.valid = valid.astype(np.bool_, copy=True)
        height, width = pixels.shape[:2]
        layout: Literal["mono", "rgb"] = "mono" if pixels.ndim == 2 else "rgb"
        self.descriptor = PanelDescriptor(
            fingerprint=SourceFingerprint(size_bytes=size_bytes, modified_ns=modified_ns),
            width=width,
            height=height,
            channel_layout=layout,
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
        self.reads = 0

    def tile_bytes(self, region: Region) -> int:
        return 32 * region.width * region.height

    def read_tile(self, region: Region, *, halo: int = 0) -> Tile:
        self.reads += 1
        actual = region.with_halo(self.descriptor.width, self.descriptor.height, halo)
        rows, columns = actual.slices
        valid = self.valid[rows, columns].copy()
        pixels = self.pixels[rows, columns].copy()
        pixels[~valid] = np.nan
        return Tile(actual, pixels, valid)


def _numpy_runner(
    transform: Callable[[str, NDArray[np.float32]], NDArray[np.float32]],
    calls: list[tuple[str, Mapping[str, float | int | bool] | None]] | None = None,
) -> ProductRunner:
    def runner(
        setup: RcAstroSetup,
        product: str,
        input_path: Path,
        output_path: Path,
        *,
        options: Mapping[str, float | int | bool] | None = None,
        device: str | None = None,
        context: JobContext = DEFAULT_JOB_CONTEXT,
    ) -> RunResult:
        del setup, device, context
        if calls is not None:
            calls.append((product, options))
        array = np.asarray(tifffile.imread(input_path), dtype=np.float32)
        result = np.asarray(transform(product, array), dtype=np.float32)
        photometric = "minisblack" if result.ndim == 2 else "rgb"
        tifffile.imwrite(output_path, result, photometric=photometric)
        return RunResult(output_path, (), 0.01)

    return runner


def _make_panel(
    seed: int,
    height: int,
    width: int,
    channels: int | None,
    low: float,
    high: float,
    invalid_count: int = 0,
) -> tuple[NDArray[np.float32], NDArray[np.bool_]]:
    rng = np.random.default_rng(seed)
    shape = (height, width) if channels is None else (height, width, channels)
    pixels = rng.uniform(low, high, shape).astype(np.float32)
    valid = np.ones((height, width), dtype=bool)
    if invalid_count > 0:
        flat_idx = rng.choice(height * width, size=invalid_count, replace=False)
        valid.ravel()[flat_idx] = False
        pixels[~valid] = np.nan
    return pixels, valid


def test_value_map() -> None:
    identity = value_map(0.0, 1.0)
    assert identity.lo == 0.0
    assert identity.hi == 1.0
    unit_samples = np.array([0.0, 0.25, 0.75, 1.0], dtype=np.float32)
    assert np.array_equal(identity.forward(unit_samples), unit_samples)
    assert np.array_equal(identity.inverse(unit_samples), unit_samples)

    sub_unit = value_map(0.2, 0.8)
    assert sub_unit.lo == 0.0
    assert sub_unit.hi == 1.0

    mapped = value_map(-0.2, 3.5)
    assert mapped.lo == pytest.approx(-0.2)
    assert mapped.hi == pytest.approx(3.5)
    samples = np.array([-0.2, 0.0, 1.25, 3.5], dtype=np.float32)
    fwd = mapped.forward(samples)
    assert fwd.dtype == np.float32
    assert fwd.min() >= 0.0
    assert fwd.max() <= 1.0
    restored = mapped.inverse(fwd)
    assert np.allclose(restored, samples, rtol=1e-6, atol=1e-6)

    for bad_lo, bad_hi in ((np.nan, 1.0), (0.0, np.inf), (-np.inf, 1.0)):
        with pytest.raises(ValueError):
            value_map(bad_lo, bad_hi)


@pytest.mark.parametrize("channels", [3, None])
def test_identity_round_trip(tmp_path: Path, channels: int | None) -> None:
    pixels, valid = _make_panel(10, 40, 37, channels, -0.3, 4.0, invalid_count=50)
    source = _ArraySource(pixels, valid)
    cache = EnhancementCache(tmp_path / "cache")
    settings = EnhancementSettings()
    calls: list[tuple[str, Mapping[str, float | int | bool] | None]] = []

    raster = enhance_panel(
        source,
        key="identity-key",
        cache=cache,
        settings=settings,
        setup=SETUP,
        ml_versions=ML,
        linear=True,
        runner=_numpy_runner(lambda _product, arr: arr, calls),
    )

    data_range = 4.3
    assert np.allclose(raster.pixels[valid], pixels[valid], atol=1e-5 * data_range)
    assert np.isnan(raster.pixels[~raster.valid]).all()
    assert np.array_equal(raster.valid, valid)
    assert raster.record.lo == pytest.approx(float(pixels[valid].min()))
    assert raster.record.hi == pytest.approx(float(pixels[valid].max()))
    assert raster.record.products == ("bxt", "nxt")
    assert raster.record.cli_version == SETUP.cli_version
    assert dict(raster.record.ml_versions) == ML
    assert [product for product, _ in calls] == ["bxt", "nxt"]


def test_cli_receives_unit_range_and_median_fill(tmp_path: Path) -> None:
    pixels, valid = _make_panel(21, 40, 37, 3, -0.3, 4.0, invalid_count=50)
    source = _ArraySource(pixels, valid)
    cache = EnhancementCache(tmp_path / "cache")
    captured: list[NDArray[np.float32]] = []

    def check_transform(product: str, arr: NDArray[np.float32]) -> NDArray[np.float32]:
        assert float(arr.min()) >= 0.0
        assert float(arr.max()) <= 1.0
        if product == "bxt":
            captured.append(arr.copy())
        return arr

    raster = enhance_panel(
        source,
        key="range-fill-key",
        cache=cache,
        settings=EnhancementSettings(),
        setup=SETUP,
        ml_versions=ML,
        linear=True,
        runner=_numpy_runner(check_transform),
    )

    assert len(captured) == 1
    cli_input = captured[0]
    invalid_y, invalid_x = np.nonzero(~valid)
    y0, x0 = int(invalid_y[0]), int(invalid_x[0])
    mapping = value_map(raster.record.lo, raster.record.hi)
    expected_fill = mapping.forward(np.median(pixels[valid], axis=0))
    assert np.allclose(cli_input[y0, x0], expected_fill, atol=1e-3)


def test_transform_inverted_into_source_units(tmp_path: Path) -> None:
    pixels, valid = _make_panel(33, 32, 32, 3, -0.3, 4.0, invalid_count=20)
    source = _ArraySource(pixels, valid)
    cache = EnhancementCache(tmp_path / "cache")

    def half_nxt(product: str, arr: NDArray[np.float32]) -> NDArray[np.float32]:
        return arr * np.float32(0.5) if product == "nxt" else arr

    raster = enhance_panel(
        source,
        key="inverse-key",
        cache=cache,
        settings=EnhancementSettings(),
        setup=SETUP,
        ml_versions=ML,
        linear=True,
        runner=_numpy_runner(half_nxt),
    )

    lo = raster.record.lo
    expected = 0.5 * (pixels[valid] - lo) + lo
    assert np.allclose(raster.pixels[valid], expected, atol=1e-5 * (raster.record.hi - lo))


def test_sky_blend(tmp_path: Path) -> None:
    pixels, valid = _make_panel(44, 64, 64, 3, 0.0, 2.0)
    source = _ArraySource(pixels, valid)
    cache = EnhancementCache(tmp_path / "cache")

    def ground_mask(region: Region) -> NDArray[np.bool_]:
        rows = np.arange(region.y, region.y + region.height)
        return np.broadcast_to((rows >= 32)[:, None], (region.height, region.width)).copy()

    runner = _numpy_runner(lambda _product, arr: arr + np.float32(0.1))

    sharp = enhance_panel(
        source,
        key="sky-sharp",
        cache=cache,
        settings=EnhancementSettings(bxt=BxtSettings(sky_only=True), nxt=None),
        setup=SETUP,
        ml_versions=ML,
        linear=True,
        ground=ground_mask,
        sky_feather_px=0.0,
        runner=runner,
    )
    delta = np.float32(0.1 * (sharp.record.hi - sharp.record.lo))
    assert np.allclose(sharp.pixels[:32], pixels[:32] + delta, atol=1e-5)
    assert np.allclose(sharp.pixels[32:], pixels[32:], atol=1e-5)

    feathered = enhance_panel(
        source,
        key="sky-feather",
        cache=cache,
        settings=EnhancementSettings(bxt=BxtSettings(sky_only=True), nxt=None),
        setup=SETUP,
        ml_versions=ML,
        linear=True,
        ground=ground_mask,
        sky_feather_px=4.0,
        runner=runner,
    )
    assert np.allclose(feathered.pixels[:16], pixels[:16] + delta, atol=1e-4)
    assert np.allclose(feathered.pixels[48:], pixels[48:], atol=1e-4)
    horizon_frac = (feathered.pixels[31:33] - pixels[31:33]) / delta
    assert np.all((horizon_frac > 0.05) & (horizon_frac < 0.95))

    whole_frame = enhance_panel(
        source,
        key="sky-off",
        cache=cache,
        settings=EnhancementSettings(bxt=BxtSettings(sky_only=False), nxt=None),
        setup=SETUP,
        ml_versions=ML,
        linear=True,
        ground=ground_mask,
        sky_feather_px=0.0,
        runner=runner,
    )
    assert np.allclose(whole_frame.pixels, pixels + delta, atol=1e-5)

    no_ground = enhance_panel(
        source,
        key="no-ground",
        cache=cache,
        settings=EnhancementSettings(bxt=BxtSettings(sky_only=True), nxt=None),
        setup=SETUP,
        ml_versions=ML,
        linear=True,
        ground=None,
        sky_feather_px=0.0,
        runner=runner,
    )
    assert np.allclose(no_ground.pixels, pixels + delta, atol=1e-5)


def test_sky_weight() -> None:
    ground = np.zeros((32, 32), dtype=bool)
    ground[16:, :] = True

    smoothed = sky_weight(ground, sigma=2.0)
    assert smoothed.shape == ground.shape
    assert smoothed.dtype == np.float32
    assert np.allclose(smoothed[:4], 1.0, atol=1e-5)
    assert np.allclose(smoothed[28:], 0.0, atol=1e-5)

    exact = sky_weight(ground, sigma=0.0)
    assert exact.dtype == np.float32
    assert np.array_equal(exact, (~ground).astype(np.float32))


def test_linear_and_product_validation(tmp_path: Path) -> None:
    pixels, valid = _make_panel(55, 24, 24, 3, 0.0, 1.0)
    source = _ArraySource(pixels, valid)
    cache = EnhancementCache(tmp_path / "cache")

    with pytest.raises(ValueError):
        enhance_panel(
            source,
            key="non-linear-bxt",
            cache=cache,
            settings=EnhancementSettings(),
            setup=SETUP,
            ml_versions=ML,
            linear=False,
            runner=_numpy_runner(lambda _product, arr: arr),
        )
    assert not cache.root.exists() or not any(cache.root.iterdir())

    with pytest.raises(ValueError):
        enhance_panel(
            source,
            key="no-products",
            cache=cache,
            settings=EnhancementSettings(bxt=None, nxt=None),
            setup=SETUP,
            ml_versions=ML,
            linear=True,
            runner=_numpy_runner(lambda _product, arr: arr),
        )

    raster = enhance_panel(
        source,
        key="non-linear-nxt",
        cache=cache,
        settings=EnhancementSettings(bxt=None, nxt=NxtSettings()),
        setup=SETUP,
        ml_versions=ML,
        linear=False,
        runner=_numpy_runner(lambda _product, arr: arr),
    )
    assert raster.record.products == ("nxt",)


def test_cache_reuse_errors_and_cancellation(tmp_path: Path) -> None:
    pixels, valid = _make_panel(66, 24, 24, 3, 0.0, 1.0)
    source = _ArraySource(pixels, valid)
    cache = EnhancementCache(tmp_path / "cache")
    calls: list[tuple[str, Mapping[str, float | int | bool] | None]] = []
    runner = _numpy_runner(lambda _product, arr: arr, calls)

    first = enhance_panel(
        source,
        key="cached-key",
        cache=cache,
        settings=EnhancementSettings(),
        setup=SETUP,
        ml_versions=ML,
        linear=True,
        runner=runner,
    )
    assert len(calls) == 2
    assert cache.is_complete("cached-key")
    assert cache.open("unknown") is None

    second = enhance_panel(
        source,
        key="cached-key",
        cache=cache,
        settings=EnhancementSettings(),
        setup=SETUP,
        ml_versions=ML,
        linear=True,
        runner=runner,
    )
    assert len(calls) == 2
    assert np.array_equal(second.pixels, first.pixels)

    def failing_runner(
        setup: RcAstroSetup,
        product: str,
        input_path: Path,
        output_path: Path,
        *,
        options: Mapping[str, float | int | bool] | None = None,
        device: str | None = None,
        context: JobContext = DEFAULT_JOB_CONTEXT,
    ) -> RunResult:
        del setup, product, input_path, output_path, options, device, context
        raise RuntimeError("boom")

    with pytest.raises(RuntimeError, match="boom"):
        enhance_panel(
            source,
            key="failed-key",
            cache=cache,
            settings=EnhancementSettings(),
            setup=SETUP,
            ml_versions=ML,
            linear=True,
            runner=failing_runner,
        )
    assert not cache.is_complete("failed-key")
    assert not cache.entry("failed-key").exists()
    assert not list(cache.root.glob("*.part"))

    checks = 0

    def cancel_on_second() -> bool:
        nonlocal checks
        checks += 1
        return checks >= 2

    with pytest.raises(MosaicCancelled):
        enhance_panel(
            source,
            key="cancelled-key",
            cache=cache,
            settings=EnhancementSettings(),
            setup=SETUP,
            ml_versions=ML,
            linear=True,
            runner=runner,
            context=JobContext(is_cancelled=cancel_on_second),
        )
    assert not cache.is_complete("cancelled-key")
    assert not cache.entry("cancelled-key").exists()
    assert not list(cache.root.glob("*.part"))


def test_cache_trim(tmp_path: Path) -> None:
    pixels, valid = _make_panel(77, 16, 16, 3, 0.0, 1.0)
    source = _ArraySource(pixels, valid)
    runner = _numpy_runner(lambda _product, arr: arr)
    cache = EnhancementCache(tmp_path / "cache")

    keys = ["entry-oldest", "entry-middle", "entry-newest"]
    for key in keys:
        enhance_panel(
            source,
            key=key,
            cache=cache,
            settings=EnhancementSettings(bxt=None, nxt=NxtSettings()),
            setup=SETUP,
            ml_versions=ML,
            linear=True,
            runner=runner,
        )
    gc.collect()

    base_time = 1_700_000_000.0
    for idx, key in enumerate(keys):
        marker = cache.entry(key) / "entry.json"
        os.utime(marker, (base_time + idx * 100.0, base_time + idx * 100.0))

    oldest_dir = cache.entry("entry-oldest")
    entry_size = sum(p.stat().st_size for p in oldest_dir.rglob("*") if p.is_file())
    cache.limit_bytes = entry_size * 2 + 10
    remaining = cache.trim(keep=frozenset({"entry-oldest"}))
    assert remaining <= cache.limit_bytes
    assert cache.is_complete("entry-oldest")
    assert not cache.is_complete("entry-middle")
    assert cache.is_complete("entry-newest")

    cache.limit_bytes = entry_size + 10
    cache.trim()
    assert not cache.is_complete("entry-oldest")
    assert cache.is_complete("entry-newest")


def test_entry_key_sensitivity(tmp_path: Path) -> None:
    path = tmp_path / "panel.fits"
    pixels, valid = _make_panel(88, 16, 16, 3, 0.0, 1.0)
    source = _ArraySource(pixels, valid)
    base_settings = EnhancementSettings(
        bxt=BxtSettings(correct_only=False, sharpen_stars=0.4),
        nxt=NxtSettings(denoise=0.5),
    )

    base = entry_key(
        path,
        source.descriptor,
        settings=base_settings,
        cli_version="2.7.0",
        ml_versions=ML,
        ground_fingerprint="ground-a",
    )

    assert base != entry_key(
        path,
        source.descriptor,
        settings=EnhancementSettings(
            bxt=BxtSettings(correct_only=False, sharpen_stars=0.8),
            nxt=base_settings.nxt,
        ),
        cli_version="2.7.0",
        ml_versions=ML,
        ground_fingerprint="ground-a",
    )
    assert base != entry_key(
        path,
        source.descriptor,
        settings=EnhancementSettings(
            bxt=base_settings.bxt,
            nxt=NxtSettings(denoise=0.9),
        ),
        cli_version="2.7.0",
        ml_versions=ML,
        ground_fingerprint="ground-a",
    )
    assert base != entry_key(
        path,
        source.descriptor,
        settings=EnhancementSettings(bxt=base_settings.bxt, nxt=None),
        cli_version="2.7.0",
        ml_versions=ML,
        ground_fingerprint="ground-a",
    )
    assert base != entry_key(
        path,
        source.descriptor,
        settings=base_settings,
        cli_version="2.8.0",
        ml_versions=ML,
        ground_fingerprint="ground-a",
    )
    assert base != entry_key(
        path,
        source.descriptor,
        settings=base_settings,
        cli_version="2.7.0",
        ml_versions={"bxt": 6.0, "nxt": 3.1},
        ground_fingerprint="ground-a",
    )
    assert base != entry_key(
        path,
        source.descriptor,
        settings=base_settings,
        cli_version="2.7.0",
        ml_versions=ML,
        ground_fingerprint="ground-b",
    )
    changed_fp = _ArraySource(pixels, valid, size_bytes=999, modified_ns=456)
    assert base != entry_key(
        path,
        changed_fp.descriptor,
        settings=base_settings,
        cli_version="2.7.0",
        ml_versions=ML,
        ground_fingerprint="ground-a",
    )

    bxt_only = EnhancementSettings(bxt=base_settings.bxt, nxt=None)
    k1 = entry_key(
        path,
        source.descriptor,
        settings=bxt_only,
        cli_version="2.7.0",
        ml_versions={"bxt": 5.0, "nxt": 3.1},
        ground_fingerprint=None,
    )
    k2 = entry_key(
        path,
        source.descriptor,
        settings=bxt_only,
        cli_version="2.7.0",
        ml_versions={"bxt": 5.0, "nxt": 9.9},
        ground_fingerprint=None,
    )
    assert k1 == k2


def test_enhanced_panel_source_and_decode_cache_keys(tmp_path: Path) -> None:
    pixels, valid = _make_panel(99, 40, 37, 3, 0.0, 2.0, invalid_count=10)
    source = _ArraySource(pixels, valid)
    cache = EnhancementCache(tmp_path / "cache")
    key = "enhanced-source-key"

    raster = enhance_panel(
        source,
        key=key,
        cache=cache,
        settings=EnhancementSettings(),
        setup=SETUP,
        ml_versions=ML,
        linear=True,
        runner=_numpy_runner(lambda _product, arr: arr),
    )
    enhanced = EnhancedPanelSource(source, raster)

    region = Region(5, 4, 10, 8)
    tile = enhanced.read_tile(region)
    rows, cols = region.slices
    assert tile.region == region
    assert np.array_equal(tile.valid, raster.valid[rows, cols])
    assert np.allclose(tile.pixels[tile.valid], raster.pixels[rows, cols][tile.valid])
    assert enhanced.descriptor.mask_provenance[-1] == PROVENANCE_PREFIX + key

    path = tmp_path / "panel.fits"
    plain_settings = _decode_settings(source)
    enhanced_settings = _decode_settings(enhanced)
    assert plain_settings is not None
    assert enhanced_settings is not None
    assert cache_key(path, source.descriptor, plain_settings) != cache_key(
        path, enhanced.descriptor, enhanced_settings
    )

    size = (source.descriptor.width, source.descriptor.height)
    mask_w, mask_h = bounded_grid(size, MASK_EDGE)
    mask = SourceMask(size, bytes([SKY]) * (mask_w * mask_h))
    plain_masked = select_content(source, mask, SKY, 64 * 1024**2)
    enhanced_masked = select_content(enhanced, mask, SKY, 64 * 1024**2)
    plain_masked_settings = _decode_settings(plain_masked)
    enhanced_masked_settings = _decode_settings(enhanced_masked)
    assert plain_masked_settings is not None
    assert enhanced_masked_settings is not None
    assert cache_key(path, plain_masked.descriptor, plain_masked_settings) != cache_key(
        path, enhanced_masked.descriptor, enhanced_masked_settings
    )


def test_settings_options() -> None:
    assert BxtSettings(correct_only=True).options() == {"correct-only": True}
    assert BxtSettings(
        correct_only=False,
        sharpen_stars=0.3,
        adjust_star_halos=-0.1,
        sharpen_nonstellar=0.4,
        auto_nonstellar_radius=False,
    ).options() == {
        "sharpen-stars": 0.3,
        "adjust-star-halos": -0.1,
        "sharpen-nonstellar": 0.4,
        "auto-nonstellar-radius": False,
    }
    assert NxtSettings(denoise=0.6, denoise_color=0.4, iterations=3).options() == {
        "denoise-intensity": 0.6,
        "denoise-color": 0.4,
        "iterations": 3,
    }
    # The CLI refuses "denoise" with "denoise-color"; one strength uses "denoise" alone.
    assert NxtSettings(denoise=0.6, denoise_color=None).options() == {
        "denoise": 0.6,
        "iterations": 2,
    }
    assert NxtSettings().options() == {
        "denoise-intensity": 0.6,
        "denoise-color": 0.9,
        "iterations": 2,
    }


def test_default_enhancement_cache(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv(CACHE_ENV, raising=False)
    monkeypatch.delenv(LIMIT_ENV, raising=False)

    monkeypatch.setenv(CACHE_ENV, "off")
    assert default_enhancement_cache() is None

    custom = tmp_path / "custom-cache"
    monkeypatch.setenv(CACHE_ENV, str(custom))
    monkeypatch.setenv(LIMIT_ENV, "2")
    cache = default_enhancement_cache()
    assert cache is not None
    assert cache.root == custom
    assert cache.limit_bytes == 2 * 1024**3

    monkeypatch.setenv(LIMIT_ENV, "not-a-number")
    with pytest.raises(ValueError):
        default_enhancement_cache()


def test_end_to_end_fake_cli(tmp_path: Path) -> None:
    setup = probe(FAKE_CLI)
    pixels, valid = _make_panel(111, 24, 30, None, 0.0, 2.0, invalid_count=15)
    source = _ArraySource(pixels, valid)
    cache = EnhancementCache(tmp_path / "cache")

    raster = enhance_panel(
        source,
        key="fake-cli-key",
        cache=cache,
        settings=EnhancementSettings(bxt=None, nxt=NxtSettings()),
        setup=setup,
        ml_versions={"nxt": 3.1},
        linear=True,
    )

    assert np.allclose(raster.pixels[valid], pixels[valid], atol=1e-5 * 2.0)
    assert np.isnan(raster.pixels[~valid]).all()


def test_read_strips_matches_single_strip(tmp_path: Path) -> None:
    pixels, valid = _make_panel(122, 21, 19, 3, -0.2, 3.0, invalid_count=12)
    source = _ArraySource(pixels, valid)
    cache = EnhancementCache(tmp_path / "cache")
    runner = _numpy_runner(lambda _product, arr: arr * np.float32(0.8) + np.float32(0.05))

    single = enhance_panel(
        source,
        key="single-strip",
        cache=cache,
        settings=EnhancementSettings(),
        setup=SETUP,
        ml_versions=ML,
        linear=True,
        runner=runner,
    )
    assert source.reads == 1
    multi = enhance_panel(
        source,
        key="multi-strip",
        cache=cache,
        settings=EnhancementSettings(),
        setup=SETUP,
        ml_versions=ML,
        linear=True,
        read_bytes=32 * 19 * 10,  # 21 rows -> 10 + 10 + 1 = 3 strips
        runner=runner,
    )

    assert source.reads == 4
    assert np.allclose(multi.pixels[valid], single.pixels[valid], atol=1e-6)
    assert np.array_equal(multi.valid, single.valid)
    assert np.isnan(multi.pixels[~valid]).all()


def test_entry_without_valid_file_is_incomplete(tmp_path: Path) -> None:
    pixels, valid = _make_panel(5, 8, 9, None, 0.0, 1.0, invalid_count=0)
    cache = EnhancementCache(tmp_path / "cache")
    enhance_panel(
        _ArraySource(pixels, valid),
        key="k",
        cache=cache,
        settings=EnhancementSettings(bxt=None),
        setup=SETUP,
        ml_versions=ML,
        linear=True,
        runner=_numpy_runner(lambda _product, arr: arr),
    )
    (cache.entry("k") / "valid.npy").unlink()
    assert not cache.is_complete("k")
    assert cache.open("k") is None


def test_settings_checked_before_cache_hit(tmp_path: Path) -> None:
    pixels, valid = _make_panel(6, 8, 9, 3, 0.0, 1.0, invalid_count=0)
    cache = EnhancementCache(tmp_path / "cache")
    kwargs = dict(key="k", cache=cache, setup=SETUP, ml_versions=ML)
    enhance_panel(
        _ArraySource(pixels, valid),
        settings=EnhancementSettings(),
        linear=True,
        runner=_numpy_runner(lambda _product, arr: arr),
        **kwargs,  # type: ignore[arg-type]
    )
    with pytest.raises(ValueError, match="linear"):
        enhance_panel(
            _ArraySource(pixels, valid),
            settings=EnhancementSettings(),
            linear=False,
            **kwargs,  # type: ignore[arg-type]
        )


def test_cache_trim_part_cleanup_and_skips_unrenamable_entry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pixels, valid = _make_panel(78, 16, 16, 3, 0.0, 1.0)
    source = _ArraySource(pixels, valid)
    runner = _numpy_runner(lambda _product, arr: arr)
    cache = EnhancementCache(tmp_path / "cache")

    keys = ["entry-oldest", "entry-middle", "entry-newest"]
    for key in keys:
        enhance_panel(
            source,
            key=key,
            cache=cache,
            settings=EnhancementSettings(bxt=None, nxt=NxtSettings()),
            setup=SETUP,
            ml_versions=ML,
            linear=True,
            runner=runner,
        )
    gc.collect()

    base_time = 1_700_000_000.0
    for idx, key in enumerate(keys):
        stamp = base_time + idx * 100.0
        os.utime(cache.entry(key) / "entry.json", (stamp, stamp))

    oldest_dir = cache.entry("entry-oldest")
    entry_size = sum(p.stat().st_size for p in oldest_dir.rglob("*") if p.is_file())
    cache.limit_bytes = entry_size * 2 + 10
    remaining = cache.trim(keep=frozenset({"entry-oldest"}))
    assert remaining == cache.size_bytes()
    assert not cache.is_complete("entry-middle")
    assert cache.is_complete("entry-oldest")
    assert cache.is_complete("entry-newest")
    assert not list(cache.root.glob("*.part"))

    locked = cache.entry("entry-oldest")
    real_rename = Path.rename

    def guarded_rename(self: Path, target: Path | str) -> Path:
        if self == locked:
            raise PermissionError("locked")
        return real_rename(self, target)

    monkeypatch.setattr(Path, "rename", guarded_rename)
    cache.limit_bytes = 0
    remaining_after = cache.trim()
    assert remaining_after == cache.size_bytes()
    assert (locked / "entry.json").is_file()
    assert (locked / "pixels.npy").is_file()
    assert cache.is_complete("entry-oldest")
    assert not cache.is_complete("entry-newest")
    assert not list(cache.root.glob("*.part"))
