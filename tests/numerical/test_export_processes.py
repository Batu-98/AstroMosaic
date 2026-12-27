"""Large exports in several processes: the same pixels, errors, cancellation and fallback."""

import ctypes
import logging
import os
import pickle
import sys
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from multiprocessing import active_children
from pathlib import Path

import numpy as np
import pytest
from astropy.io import fits
from astropy.wcs import WCS
from composition_scene import scene_project
from mosaic_reference import CENTER, SCALE_ARCSEC, WEIGHTS, write_reference_panels
from numpy.typing import NDArray

from astromosaic.core import Region, Tile
from astromosaic.core.job import JobContext, MosaicCancelled
from astromosaic.core.resources import (
    WORKERS_ENV,
    on_performance_cores,
    performance_cpu_sets,
    performance_workers,
)
from astromosaic.io import open_panel
from astromosaic.photometry.photo import PhotoTone
from astromosaic.photometry.photo_settings import PhotoProfile, PhotoSettings
from astromosaic.pipeline import export_processes
from astromosaic.pipeline.composition import _radius, layered_raster
from astromosaic.pipeline.export_processes import (
    _load,
    _share,
    _wcs_numbers,
    process_tiles,
    thread_shares,
)
from astromosaic.pipeline.gpu_scene import ALPHA_SIGMA_PX
from astromosaic.pipeline.mosaic import (
    RenderSpec,
    _ordered_tiles,
    _ProfileTotals,
    _RasterPlan,
    _RenderedTile,
    _Scale,
    _WorkingBudget,
    render_mosaic,
)
from astromosaic.storage.project import _layer_sets, render_project_composition_photo

_SPEC = RenderSpec(CENTER, (15, 9), SCALE_ARCSEC, tile_size=2)


_SPLIT = JobContext(split_export=True)


@pytest.fixture
def split(monkeypatch: pytest.MonkeyPatch) -> None:
    """Split every export, however small, on every computer."""
    monkeypatch.setenv(WORKERS_ENV, "12")
    monkeypatch.setattr(export_processes, "MIN_PIXELS", 1)
    monkeypatch.setattr(export_processes, "available_memory_bytes", lambda: None)


@pytest.mark.parametrize(
    ("threads", "shares"),
    [(1, ()), (8, ()), (11, ()), (12, (3, 3, 3, 3)), (14, (4, 4, 3, 3)), (20, (5, 5, 5, 5))],
)
def test_every_process_gets_three_threads_or_there_is_one_process(
    threads: int, shares: tuple[int, ...]
) -> None:
    assert thread_shares(threads) == shares


def test_the_arrays_of_a_tile_stay_below_the_size_that_windows_maps_anew() -> None:
    limit = 508 * 1024
    assert (export_processes.TILE + 2 * _radius(ALPHA_SIGMA_PX)) ** 2 * 8 < limit
    assert export_processes.CHUNK_PIXELS * 3 * 8 < limit


def _chosen_cpu_sets() -> set[int]:
    """The CPU sets that the calling thread prefers."""
    kernel = ctypes.WinDLL("kernel32")
    kernel.GetCurrentThread.restype = ctypes.c_void_p
    kernel.GetThreadSelectedCpuSets.argtypes = (
        ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong, ctypes.c_void_p,
    )
    ids, count = (ctypes.c_ulong * 1024)(), ctypes.c_ulong()
    assert kernel.GetThreadSelectedCpuSets(
        kernel.GetCurrentThread(), ids, 1024, ctypes.byref(count)
    )
    return set(ids[: count.value])


@pytest.mark.skipif(sys.platform != "win32", reason="CPU sets are a Windows feature")
def test_an_export_prefers_the_performance_cores_only_while_it_runs() -> None:
    seen: list[set[int]] = []

    def render(region: Region, *_: object) -> _RenderedTile:
        seen.append(_chosen_cpu_sets())
        raise ValueError("enough")

    for export in (True, False):
        with pytest.raises(ValueError, match="enough"):
            list(
                _ordered_tiles(
                    [Region(0, 0, 4, 4)], render, 100, 2, JobContext(), (1.0, 1.0), [],
                    export=export,
                )
            )
    assert seen == [set(performance_cpu_sets()), set()]
    with on_performance_cores():
        assert _chosen_cpu_sets() == set(performance_cpu_sets())
    assert _chosen_cpu_sets() == set()


def test_performance_workers_follow_the_setting_and_the_cores(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(WORKERS_ENV, "5")
    assert performance_workers() == 5
    monkeypatch.delenv(WORKERS_ENV)
    usable = os.process_cpu_count() or 1
    assert performance_workers() == min(usable, len(performance_cpu_sets()) or usable)


def _picture(raster: _RasterPlan, export: bool) -> tuple[list[NDArray[np.generic]], int]:
    width, height = raster.size
    pixels = np.full((height, width), np.nan, np.float32)
    codes = np.zeros((height, width), np.uint8)
    profile = _ProfileTotals()
    budget = _WorkingBudget(raster.spec.working_bytes)
    for rendered in raster.tiles(
        width, height, budget, _SPLIT, export=export, profile=profile
    ):
        assert np.isnan(pixels[rendered.tile.region.slices]).all(), "a tile came twice"
        pixels[rendered.tile.region.slices] = rendered.tile.pixels
        if rendered.contributions is not None:
            codes[rendered.tile.region.slices] = rendered.contributions
    return [pixels, codes], profile.workers


@pytest.mark.usefixtures("split")
def test_a_sky_and_ground_export_equals_that_of_one_process(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    project = scene_project(tmp_path)
    with _layer_sets(project, JobContext()) as (sky, ground, _), caplog.at_level(logging.WARNING):
        raster = layered_raster(sky, ground)
        (pixels, codes), workers = _picture(raster, export=True)
        (expected, expected_codes), _ = _picture(raster, export=False)
    assert workers == 12 and not caplog.records
    np.testing.assert_array_equal(pixels, expected)
    np.testing.assert_array_equal(codes, expected_codes)
    assert set(np.unique(codes)) >= {1, 2, 3}
    assert not active_children()


@pytest.mark.usefixtures("split")
def test_a_written_mosaic_equals_that_of_one_process(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    inputs = write_reference_panels(tmp_path)
    shared = render_mosaic(inputs, tmp_path / "shared.fits", _SPEC, weights=WEIGHTS, context=_SPLIT)
    monkeypatch.setenv(WORKERS_ENV, "1")
    single = render_mosaic(inputs, tmp_path / "single.fits", _SPEC, weights=WEIGHTS, context=_SPLIT)
    with fits.open(tmp_path / "shared.fits") as a, fits.open(tmp_path / "single.fits") as b:
        for number in (0, 1):
            np.testing.assert_array_equal(a[number].data, b[number].data)
    assert shared.profile is not None and shared.profile.workers == 12
    assert "One process renders" not in caplog.text
    assert (shared.covered_pixels, shared.tiles) == (single.covered_pixels, single.tiles)
    assert 0 < shared.peak_reserved_bytes <= _SPEC.working_bytes


@pytest.mark.usefixtures("split")
def test_an_export_is_split_only_when_chosen(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[tuple[int, ...]] = []

    def lost(_regions: object, _render: object, _limit: int, shares: tuple[int, ...],
             *_: object) -> Iterator[_RenderedTile]:
        asked.append(shares)
        raise export_processes.ProcessesLost("test")

    monkeypatch.setattr(export_processes, "process_tiles", lost)
    inputs = write_reference_panels(tmp_path)
    render_mosaic(inputs, tmp_path / "one.fits", _SPEC, weights=WEIGHTS)
    assert not asked
    with monkeypatch.context() as patch:
        patch.setattr(export_processes, "MIN_PIXELS", 10**9)
        render_mosaic(inputs, tmp_path / "small.fits", _SPEC, weights=WEIGHTS, context=_SPLIT)
    assert not asked
    render_mosaic(inputs, tmp_path / "four.fits", _SPEC, weights=WEIGHTS, context=_SPLIT)
    assert asked == [(3, 3, 3, 3)]


@pytest.mark.usefixtures("split")
@pytest.mark.parametrize("suffix", ["tif", "png", "jpg", "fits"])
def test_a_photo_file_equals_that_of_one_process(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, suffix: str
) -> None:
    project = replace(
        scene_project(tmp_path, photo=True), photo_settings=PhotoSettings(PhotoProfile("srgb"))
    )
    results = []
    for name in ("shared", "single"):
        if name == "single":
            monkeypatch.setenv(WORKERS_ENV, "1")
        results.append(
            render_project_composition_photo(
                project, tmp_path / f"{name}.{suffix}", _SPLIT, tone=PhotoTone(0.3)
            )
        )
    assert [r.profile.workers for r in results if r.profile] == [12, 1]
    assert "One process renders" not in caplog.text
    shared, single = (tmp_path / f"{name}.{suffix}" for name in ("shared", "single"))
    if suffix != "fits":
        assert shared.read_bytes() == single.read_bytes()
        return
    with fits.open(shared) as a, fits.open(single) as b:
        assert len(a) == len(b) > 1
        for left, right in zip(a, b, strict=True):
            np.testing.assert_array_equal(left.data, right.data)


@pytest.mark.usefixtures("split")
def test_a_cancelled_export_leaves_no_file_and_no_process(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    inputs = write_reference_panels(tmp_path)
    before = set(tmp_path.iterdir())
    progress: list[int] = []
    context = JobContext(
        is_cancelled=lambda: len(progress) >= 3,
        on_progress=lambda done, _: progress.append(done),
        split_export=True,
    )
    with pytest.raises(MosaicCancelled):
        render_mosaic(inputs, tmp_path / "no.fits", _SPEC, weights=WEIGHTS, context=context)
    assert set(tmp_path.iterdir()) == before
    assert not active_children()
    assert "One process renders" not in caplog.text


@pytest.mark.usefixtures("split")
def test_an_error_of_the_caller_ends_the_processes_at_once(tmp_path: Path) -> None:
    def fail(_done: int, _total: int) -> None:
        assert active_children()
        raise OSError("The disk is full.")

    context = JobContext(on_progress=fail, split_export=True)
    inputs = write_reference_panels(tmp_path)
    with pytest.raises(OSError, match="disk is full") as raised:
        render_mosaic(inputs, tmp_path / "no.fits", _SPEC, weights=WEIGHTS, context=context)
    assert raised.value.__traceback__ is not None  # which holds the frames of the export
    assert not active_children()


def test_a_projection_with_crota_is_not_sent() -> None:
    header = fits.Header(
        {"CTYPE1": "RA---TAN", "CTYPE2": "DEC--TAN", "CDELT1": -0.1, "CDELT2": 0.1, "CROTA2": 30.0}
    )
    with pytest.raises(pickle.PicklingError, match="CROTA"):
        _wcs_numbers(WCS(header))


# Renderers that a process can import.


def _numbered(
    region: Region, scale: _Scale, budget: _WorkingBudget, context: JobContext
) -> _RenderedTile:
    budget.reserve(10 + region.x)
    pixels = np.full((1, 1), region.x, np.float32)
    return _RenderedTile(Tile(region, pixels, np.ones((1, 1), np.bool_)), 0)


def _failing(
    region: Region, scale: _Scale, budget: _WorkingBudget, context: JobContext
) -> _RenderedTile:
    if region.x == 5:
        raise ValueError("panel.fits: broken")
    return _numbered(region, scale, budget, context)


def _ending(
    region: Region, scale: _Scale, budget: _WorkingBudget, context: JobContext
) -> _RenderedTile:
    if region.x == 9 and threading.current_thread() is not threading.main_thread():
        from multiprocessing import parent_process

        if parent_process() is not None:
            os._exit(3)
    return _numbered(region, scale, budget, context)


_REGIONS = [Region(x, 0, 1, 1) for x in range(40)]


@pytest.mark.usefixtures("split")
def test_tiles_keep_their_order_and_can_be_changed() -> None:
    peaks: list[int] = []
    tiles = list(process_tiles(_REGIONS, _numbered, 100, (2, 1), JobContext(), peaks))
    assert [tile.tile.region.x for tile in tiles] == list(range(40))
    assert peaks == [10 + x for x in range(40)]
    assert tiles[0].tile.pixels.flags.writeable  # the photo encoding works in place


@pytest.mark.usefixtures("split")
def test_an_error_of_a_tile_comes_in_its_turn() -> None:
    seen = []
    with pytest.raises(ValueError, match=r"panel\.fits: broken"):
        for tile in process_tiles(_REGIONS, _failing, 100, (1, 1), JobContext(), []):
            seen.append(tile.tile.region.x)
    assert seen == [0, 1, 2, 3, 4]
    assert not active_children()


@contextmanager
def _plan(render_tile: object) -> Iterator[_RasterPlan]:
    spec = RenderSpec(CENTER, (40, 1), SCALE_ARCSEC, tile_size=1)
    yield _RasterPlan(render_tile, 1, 1, fits.Header(), (40, 1), spec)  # type: ignore[arg-type]


@pytest.mark.usefixtures("split")
@pytest.mark.parametrize("reason", ["ended", "not sendable", "little memory"])
def test_one_process_finishes_what_the_processes_cannot(
    reason: str, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    def local(*args: object) -> _RenderedTile:
        return _numbered(*args)  # type: ignore[arg-type]

    if reason == "little memory":
        monkeypatch.setattr(export_processes, "available_memory_bytes", lambda: 1024)
    with _plan({"ended": _ending, "not sendable": local}.get(reason, _numbered)) as raster:
        (pixels, _), _ = _picture(raster, export=True)
    assert pixels[0].tolist() == list(range(40))
    assert "One process renders" in caplog.text
    assert not active_children()


@pytest.mark.parametrize("suffix", ["fits", "tiff", "xisf"])
def test_a_panel_file_is_opened_again_and_compared(tmp_path: Path, suffix: str) -> None:
    path = tmp_path / f"panel.{suffix}"
    render_mosaic(write_reference_panels(tmp_path), path, _SPEC, weights=WEIGHTS)
    region = Region(2, 1, 9, 6)
    with open_panel(path) as source:
        expected = source.read_tile(region)
        block, spans = _share(source.read_tile)  # type: ignore[arg-type]
        try:
            tile = _load(block, spans)(region)  # type: ignore[call-arg]
            assert isinstance(tile, Tile)
            np.testing.assert_array_equal(tile.pixels, expected.pixels)
            np.testing.assert_array_equal(tile.valid, expected.valid)
            os.utime(path, ns=(1, 1))
            with pytest.raises(ValueError, match="changed during the export"):
                _load(block, spans)
        finally:
            export_processes._open_files.close()
            block.close()
            block.unlink()


def test_part_of_a_mapped_file_is_mapped_again(tmp_path: Path) -> None:
    np.save(tmp_path / "a.npy", np.arange(300_000, dtype=np.uint16).reshape(500, 600))
    mapped = np.load(tmp_path / "a.npy", mmap_mode="r")
    for view in (mapped, mapped[200:300], mapped[:, 3:9]):
        again, arguments = export_processes._reduce_mapped(view)
        np.testing.assert_array_equal(again(*arguments), view)
    assert again is np.asarray and export_processes._reduce_mapped(mapped)[0] is not np.asarray


