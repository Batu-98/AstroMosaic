import threading
import time
from pathlib import Path

import numpy as np
import pytest
from astropy.io import fits
from mosaic_reference import CENTER, SCALE_ARCSEC, WEIGHTS, write_reference_panels
from numpy.typing import NDArray

from astromosaic.core import Region, Tile
from astromosaic.core.job import JobContext, MosaicCancelled
from astromosaic.core.resources import WORKERS_ENV, default_working_bytes
from astromosaic.pipeline.mosaic import (
    DEFAULT_TILE_SIZE,
    EXPORT_TILE_SIZE,
    LEGACY_TILE_SIZE,
    LEGACY_WORKING_BYTES,
    MIB,
    MosaicResult,
    RenderSpec,
    _ordered_tiles,
    _RenderedTile,
    _Scale,
    _tiling,
    _WorkingBudget,
    preview_mosaic,
    render_mosaic,
)
from astromosaic.pipeline.smoke import write_smoke_panel
from astromosaic.storage.project import (
    FileReference,
    MosaicProject,
    ProjectPanel,
    load_project,
    save_project,
)

_SPEC = RenderSpec(CENTER, (15, 9), SCALE_ARCSEC, tile_size=2)


def _render(
    inputs: tuple[Path, Path], destination: Path, workers: int, monkeypatch: pytest.MonkeyPatch
) -> tuple[MosaicResult, NDArray[np.float32], NDArray[np.uint8]]:
    monkeypatch.setenv(WORKERS_ENV, str(workers))
    result = render_mosaic(inputs, destination, _SPEC, weights=WEIGHTS)
    with fits.open(destination) as written:
        return result, written[0].data.copy(), written[1].data.copy()


def test_parallel_export_matches_one_worker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    inputs = write_reference_panels(tmp_path)
    serial, serial_pixels, serial_coverage = _render(inputs, tmp_path / "one.fits", 1, monkeypatch)
    parallel, pixels, coverage = _render(inputs, tmp_path / "four.fits", 4, monkeypatch)

    np.testing.assert_array_equal(pixels, serial_pixels)
    np.testing.assert_array_equal(coverage, serial_coverage)
    assert (parallel.covered_pixels, parallel.tiles) == (serial.covered_pixels, serial.tiles)
    assert serial.profile is not None and parallel.profile is not None
    assert (serial.profile.workers, parallel.profile.workers) == (1, 4)
    assert parallel.profile.tiles == parallel.tiles == 40
    assert parallel.profile.tile_size == 2
    assert parallel.peak_reserved_bytes <= _SPEC.working_bytes


def test_parallel_preview_matches_one_worker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    inputs = write_reference_panels(tmp_path)
    frames = []
    for workers in (1, 3):
        monkeypatch.setenv(WORKERS_ENV, str(workers))
        frames.append(preview_mosaic(inputs, _SPEC, weights=WEIGHTS))
    np.testing.assert_array_equal(frames[1].tile.pixels, frames[0].tile.pixels)
    np.testing.assert_array_equal(frames[1].tile.valid, frames[0].tile.valid)
    assert frames[1].profile is not None and frames[1].profile.workers == 3


def test_cancelled_parallel_export_publishes_nothing_and_stops_workers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    inputs = write_reference_panels(tmp_path)
    monkeypatch.setenv(WORKERS_ENV, "4")
    destination = tmp_path / "cancelled.fits"
    before = set(tmp_path.iterdir())
    progress: list[int] = []
    context = JobContext(
        is_cancelled=lambda: len(progress) >= 3, on_progress=lambda done, _: progress.append(done)
    )
    with pytest.raises(MosaicCancelled):
        render_mosaic(inputs, destination, _SPEC, weights=WEIGHTS, context=context)
    assert set(tmp_path.iterdir()) == before
    assert not [t for t in threading.enumerate() if t.name.startswith("astromosaic-tile")]


def test_ordered_tiles_keep_submission_order_and_bound_the_queue() -> None:
    regions = [Region(x, 0, 1, 1) for x in range(24)]
    active = 0
    most = 0
    lock = threading.Lock()
    threads: set[str] = set()

    def render(
        region: Region, scale: _Scale, budget: _WorkingBudget, context: JobContext
    ) -> _RenderedTile:
        nonlocal active, most
        with lock:
            active += 1
            most = max(most, active)
            threads.add(threading.current_thread().name)
        time.sleep(0.002 * (region.x % 4))  # later tiles often finish first
        budget.reserve(10 + region.x)
        with lock:
            active -= 1
        tile = Tile(region, np.zeros((1, 1), np.float32), np.ones((1, 1), np.bool_))
        return _RenderedTile(tile, 0)

    peaks: list[int] = []
    order = [
        rendered.tile.region.x
        for rendered in _ordered_tiles(regions, render, 100, 4, JobContext(), (1.0, 1.0), peaks)
    ]
    assert order == list(range(24))
    assert most <= 4 and len(threads) > 1
    assert sorted(peaks) == [10 + x for x in range(24)]


def test_ordered_tiles_surface_worker_errors() -> None:
    def render(
        region: Region, scale: _Scale, budget: _WorkingBudget, context: JobContext
    ) -> _RenderedTile:
        if region.x == 5:
            raise ValueError("panel 2: unreadable")
        context.check_cancelled()
        tile = Tile(region, np.zeros((1, 1), np.float32), np.ones((1, 1), np.bool_))
        return _RenderedTile(tile, 0)

    regions = (Region(x, 0, 1, 1) for x in range(40))
    with pytest.raises(ValueError, match="unreadable"):
        list(_ordered_tiles(regions, render, 100, 3, JobContext(), (1.0, 1.0), []))
    assert not [t for t in threading.enumerate() if t.name.startswith("astromosaic-tile")]


def test_tiling_scales_tiles_and_workers_with_the_budget(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(WORKERS_ENV, "8")
    large = Region(0, 0, 20_000, 10_000)
    assert _tiling(None, large, 8 * 1024 * MIB, 3, export=False, serial=False) == (
        DEFAULT_TILE_SIZE,
        8,
    )
    # A 1024 px export tile needs four times the bytes; it is used only without losing workers.
    assert (
        _tiling(None, large, 8 * 1024 * MIB, 1, export=True, serial=False)[0] == DEFAULT_TILE_SIZE
    )
    assert _tiling(None, large, 64 * 1024 * MIB, 1, export=True, serial=False) == (
        EXPORT_TILE_SIZE,
        8,
    )
    assert _tiling(None, large, LEGACY_WORKING_BYTES, 1, export=False, serial=False)[1] == 1
    assert _tiling(None, large, 8 * 1024 * MIB, 1, export=False, serial=True)[1] == 1
    assert _tiling(None, Region(0, 0, 512, 512), 8 * 1024 * MIB, 1, export=False, serial=False) == (
        128,
        8,
    )
    assert _tiling(77, large, 8 * 1024 * MIB, 1, export=True, serial=False) == (77, 8)
    monkeypatch.setenv(WORKERS_ENV, "none")
    with pytest.raises(ValueError, match=WORKERS_ENV):
        _tiling(None, large, 8 * 1024 * MIB, 1, export=False, serial=False)


def test_automatic_resources_round_trip_through_former_default_values(tmp_path: Path) -> None:
    source = tmp_path / "panel.fits"
    write_smoke_panel(source)
    panel = ProjectPanel(FileReference.capture(source), 1.0)
    automatic = RenderSpec((10.0, 20.0), (64, 48), 2.0)
    assert automatic.working_bytes == default_working_bytes()
    assert 1 <= automatic.working_bytes <= 8 * 1024 * MIB

    path = tmp_path / "auto.astromosaic"
    save_project(path, MosaicProject((panel,), automatic, "L", False))
    text = path.read_text(encoding="utf-8")
    assert f'"tile_size": {LEGACY_TILE_SIZE}' in text
    assert f'"max_working_bytes": {LEGACY_WORKING_BYTES}' in text
    assert load_project(path).render == automatic

    explicit = RenderSpec((10.0, 20.0), (64, 48), 2.0, tile_size=256, max_working_bytes=96 * MIB)
    path = tmp_path / "explicit.astromosaic"
    save_project(path, MosaicProject((panel,), explicit, "L", False))
    reopened = load_project(path).render
    assert (reopened.tile_size, reopened.working_bytes) == (256, 96 * MIB)
