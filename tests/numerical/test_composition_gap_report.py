"""Horizon gap reporting through cached, photo and preview sky sources (S3 review F1, F5)."""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from astropy.io import fits
from composition_scene import DRIFT_DEG, scene_project
from numpy.typing import NDArray

from astromosaic.core import Region, Tile
from astromosaic.core.job import JobContext
from astromosaic.io.decode_cache import CACHE_ENV, CachedPanelSource
from astromosaic.photometry.photo_settings import PhotoProfile, PhotoSettings
from astromosaic.pipeline.composition import layered_raster
from astromosaic.pipeline.mosaic import (
    GAP_FILL_CODE,
    LayerReport,
    RenderSpec,
    _GapRuns,
    _prepare_mosaic,
    _PreparedMosaic,
    _preview_frame,
    _RasterPlan,
    _RenderedTile,
    _WorkingBudget,
    _write_raster,
)
from astromosaic.pipeline.photo_preparation import SkyRenderIntent
from astromosaic.pipeline.step_store import STORE_ENV
from astromosaic.storage.project import (
    MosaicProject,
    _layer_sets,
    _verified_ground_inputs,
    _verified_inputs,
    render_project_composition_photo,
)


@contextmanager
def _prepared(
    project: MosaicProject, intent: SkyRenderIntent
) -> Iterator[tuple[_PreparedMosaic, _PreparedMosaic]]:
    """The sky set (with the gap fill) and ground set of ``project`` for one render intent."""
    context = JobContext()
    ground = _verified_ground_inputs(project, context, project.sky_indices())
    assert ground is not None
    with (
        _prepare_mosaic(
            spec=project.render,
            destination=None,
            context=context,
            gap_band_px=20,
            refine_edges=True,
            intent=intent,
            **_verified_inputs(project, context),
        ) as sky,
        _prepare_mosaic(
            spec=sky.spec,
            destination=None,
            context=context,
            fixed_grid=True,
            refine_edges=True,
            intent=intent,
            **ground.inputs,
        ) as ground_set,
    ):
        yield sky, ground_set


def _gap_codes(raster: _RasterPlan) -> NDArray[np.bool_]:
    width, height = raster.size
    gap = np.zeros((height, width), dtype=np.bool_)
    budget = _WorkingBudget(raster.spec.working_bytes)
    for rendered in raster.tiles(width, height, budget, JobContext()):
        assert rendered.contributions is not None
        gap[rendered.tile.region.slices] = (rendered.contributions & GAP_FILL_CODE) != 0
    return gap


def _photo_project(tmp_path: Path) -> MosaicProject:
    project = scene_project(tmp_path, drift_deg=DRIFT_DEG, photo=True)
    return replace(project, photo_settings=PhotoSettings(PhotoProfile("srgb")))


def test_cached_preview_sources_still_report_the_gap_fill(tmp_path: Path) -> None:
    project = scene_project(tmp_path, drift_deg=DRIFT_DEG)
    with _prepared(project, "scientific") as (sky, ground_set):
        # The joint tonal solve reads the decode cache but keeps the gap-filled sources.
        assert sky.tonal is not None
        assert not any(isinstance(panel.source, CachedPanelSource) for panel in sky.panels)
        reference = _gap_codes(layered_raster(sky, ground_set))
    with _prepared(project, "preview") as (sky, ground_set):
        assert all(isinstance(panel.source, CachedPanelSource) for panel in sky.panels)
        gap = _gap_codes(layered_raster(sky, ground_set))
    assert reference.any()
    assert abs(int(gap.sum()) - int(reference.sum())) <= 0.02 * reference.sum()


@pytest.mark.parametrize("intent", ["scientific", "preview"])
def test_gap_fit_fallback_survives_the_decode_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, intent: SkyRenderIntent
) -> None:
    from astromosaic.pipeline import horizon_gap

    monkeypatch.setattr(horizon_gap, "MIN_SAMPLES", 10**9)
    with _prepared(scene_project(tmp_path), intent) as (sky, ground_set):
        report = layered_raster(sky, ground_set).layers
    assert report is not None and report.gap_fit_fallback == 3


def _codes(rows: list[str]) -> NDArray[np.uint8]:
    """A contribution raster from rows of ``.`` (sky) and ``g`` (sky gap fill)."""
    return np.array([[5 if c == "g" else 1 for c in row] for row in rows], dtype=np.uint8)


def test_gap_runs_measure_the_tallest_contiguous_run_not_the_column_sum() -> None:
    runs = _GapRuns(Region(0, 0, 2, 9))
    runs.add(Region(0, 0, 2, 9), _codes(["g.", "g.", "g.", "..", "g.", "g.", "g.", "g.", ".g"]))
    assert runs.filled == 8 and runs.tallest == 4  # the column sum would say 7


def test_gap_runs_join_a_run_split_across_a_tile_boundary() -> None:
    runs = _GapRuns(Region(10, 0, 2, 8))
    runs.add(Region(10, 0, 2, 4), _codes(["..", "g.", "g.", "gg"]))
    runs.add(Region(10, 4, 2, 4), _codes(["g.", "g.", "..", "g."]))
    assert runs.tallest == 5 and runs.filled == 7


def test_gap_runs_do_not_join_tiles_that_are_not_adjacent_rows() -> None:
    runs = _GapRuns(Region(0, 0, 1, 12))
    runs.add(Region(0, 4, 1, 4), _codes(["g", "g", "g", "g"]))
    runs.add(Region(0, 0, 1, 4), _codes(["g", "g", "g", "g"]))  # above, out of order
    runs.add(Region(0, 10, 1, 2), _codes(["g", "g"]))  # below a skipped row band
    assert runs.tallest == 4


def _tallest_run(gap: NDArray[np.bool_]) -> int:
    tallest = 0
    for column in gap.T:
        run = 0
        for value in column:
            run = run + 1 if value else 0
            tallest = max(tallest, run)
    return tallest


def test_export_reports_the_gap_of_its_contribution_raster(tmp_path: Path) -> None:
    project = scene_project(tmp_path, drift_deg=DRIFT_DEG)
    output = tmp_path / "composition.fits"
    with _prepared(project, "scientific") as prepared:
        plan = layered_raster(*prepared)
        small = replace(plan, spec=replace(plan.spec, tile_size=32))  # some runs cross tiles
        exported = _write_raster(small, output, JobContext()).layers
    gap = (np.asarray(fits.getdata(output, "LAYERS")) & GAP_FILL_CODE) != 0
    assert exported is not None and gap.any()
    assert exported.filled_px == int(gap.sum())
    assert exported.max_gap_px == _tallest_run(gap) >= 8


def _block_plan() -> _RasterPlan:
    """A 200 x 100 layered raster whose gap fill is output rows 40-59 of columns 30-129."""
    size = (200, 100)

    def render(
        region: Region, scale: tuple[float, float], budget: _WorkingBudget, context: JobContext
    ) -> _RenderedTile:
        x = (np.arange(region.x, region.x + region.width) + 0.5) * scale[0]
        y = (np.arange(region.y, region.y + region.height) + 0.5) * scale[1]
        gap = ((y >= 40) & (y < 60))[:, None] & ((x >= 30) & (x < 130))[None, :]
        shape = (region.height, region.width)
        tile = Tile(region, np.ones(shape, np.float32), np.ones(shape, np.bool_))
        return _RenderedTile(tile, 0, np.where(gap, 5, 1).astype(np.uint8))

    spec = RenderSpec((0.0, 0.0), size, 1.0, tile_size=16, max_working_bytes=256 * 1024**2)
    return _RasterPlan(
        render, 1, 1, fits.Header(), size, spec, seam_width=0.0, layers=LayerReport(0)
    )


@pytest.mark.parametrize(
    ("size", "samples", "window"),
    [((100, 50), 1, None), ((100, 50), 2, None), ((60, 40), 1, Region(20, 30, 60, 40))],
)
def test_preview_reports_the_gap_in_output_pixels(
    size: tuple[int, int], samples: int, window: Region | None
) -> None:
    plan = _block_plan()
    report = _preview_frame(plan, size, JobContext(), 0, 1, samples=samples, window=window).layers
    columns = 100 if window is None else 50  # the window holds output columns 20-79
    assert report is not None
    assert report.max_gap_px == 20 and report.filled_px == 20 * columns


@pytest.mark.parametrize("cache", ["on", "off"])
def test_photo_sources_report_the_gap_fill_and_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, cache: str
) -> None:
    if cache == "off":
        monkeypatch.setenv(CACHE_ENV, "off")
    project = _photo_project(tmp_path)
    context = JobContext()
    with _layer_sets(project, context, photo=True) as (sky, ground_set, _):
        assert sky.gap_band_px > 0
        gap = _gap_codes(layered_raster(sky, ground_set))
    assert 8 <= int(gap.sum(axis=0).max()) <= 14  # about 12 rows of drift
    exported = render_project_composition_photo(
        project, tmp_path / "composition.tif", context, tone=None
    ).layers
    assert exported is not None and exported.filled_px > 0 and exported.max_gap_px >= 8
    from astromosaic.pipeline import horizon_gap

    monkeypatch.setenv(STORE_ENV, "off")  # the saved fits do not know the changed constant
    monkeypatch.setattr(horizon_gap, "MIN_SAMPLES", 10**9)
    with _layer_sets(project, context, photo=True) as (sky, ground_set, _):
        report = layered_raster(sky, ground_set).layers
    assert report is not None and report.gap_fit_fallback == 3
