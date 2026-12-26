"""Two-layer composition of a Sky + Ground project: alpha, blending and the layered raster (S3)."""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from typing import cast

import numpy as np
import pytest
from composition_scene import (
    DRIFT_DEG,
    GROUND_LEVEL,
    LENS,
    SKY_LEVEL,
    scene_project,
)
from numpy.typing import NDArray

from astromosaic.alignment.ground_placement import GroundLayerPlacement, gap_band_px
from astromosaic.core import Region, Tile
from astromosaic.core.job import JobContext, MosaicCancelled
from astromosaic.io import PanelSource
from astromosaic.pipeline.composition import (
    LayerView,
    blend_layers,
    ground_alpha,
    layered_raster,
)
from astromosaic.pipeline.gpu_scene import ALPHA_SIGMA_PX
from astromosaic.pipeline.mosaic import (
    _prepare_mosaic,
    _PreparedMosaic,
    _RasterPlan,
    _RenderedTile,
    _WorkingBudget,
)
from astromosaic.pipeline.step_store import STORE_ENV
from astromosaic.storage.project import (
    MosaicProject,
    _verified_ground_inputs,
    _verified_inputs,
)

FloatArray = NDArray[np.float64]


def _tile(values: NDArray[np.float32], valid: NDArray[np.bool_]) -> _RenderedTile:
    region = Region(0, 0, values.shape[1], values.shape[0])
    return _RenderedTile(Tile(region, values, valid), 0)


def test_alpha_is_one_inside_zero_outside_and_monotone_across_an_edge() -> None:
    valid = np.zeros((100, 20), dtype=np.bool_)
    valid[50:] = True
    alpha = ground_alpha(valid)
    assert alpha.dtype == np.float32 and alpha.min() >= 0.0 and alpha.max() <= 1.0
    assert (alpha[56:] > 0.999).all() and (alpha[:44] < 0.001).all()
    assert (np.diff(alpha, axis=0) >= -1e-7).all()
    width = int(np.count_nonzero((alpha[:, 10] > 0.02) & (alpha[:, 10] < 0.98)))
    assert 2 <= width <= 2 * ALPHA_SIGMA_PX * 4


def test_blend_takes_one_layer_where_the_other_is_invalid() -> None:
    sky = _tile(np.full((2, 2), 10.0, np.float32), np.array([[True, True], [False, False]]))
    ground = _tile(np.full((2, 2), 20.0, np.float32), np.array([[False, True], [True, False]]))
    blended = blend_layers(sky, ground, np.full((2, 2), 0.5, np.float32))
    assert blended.tile.pixels[0, 0] == 10.0 and blended.tile.pixels[1, 0] == 20.0
    assert blended.tile.valid.tolist() == [[True, True], [True, False]]
    assert blended.contributions is not None
    assert blended.contributions.tolist() == [[1, 3], [2, 0]]


def test_overlap_is_the_alpha_weighted_mean() -> None:
    both = np.ones((1, 1), dtype=np.bool_)
    blended = blend_layers(
        _tile(np.full((1, 1), 10.0, np.float32), both),
        _tile(np.full((1, 1), 20.0, np.float32), both),
        np.full((1, 1), 0.25, np.float32),
    )
    assert blended.tile.pixels[0, 0] == pytest.approx(12.5)


def test_an_all_ground_and_an_all_sky_tile_have_no_nan() -> None:
    values = np.full((8, 8), 5.0, np.float32)
    on, off = np.ones((8, 8), np.bool_), np.zeros((8, 8), np.bool_)
    only_ground = blend_layers(_tile(values, off), _tile(values, on), ground_alpha(on))
    only_sky = blend_layers(_tile(values, on), _tile(values, off), ground_alpha(off))
    for result in (only_ground, only_sky):
        assert result.tile.valid.all() and np.isfinite(result.tile.pixels).all()


@contextmanager
def _prepared(
    project: MosaicProject, gap_band_px: int = 0, refine_edges: bool = False
) -> Iterator[tuple[_PreparedMosaic, _PreparedMosaic]]:
    context = JobContext()
    sky_inputs = _verified_inputs(project, context)
    ground = _verified_ground_inputs(project, context, project.sky_indices())
    assert ground is not None
    with (
        _prepare_mosaic(
            spec=project.render,
            destination=None,
            context=context,
            gap_band_px=gap_band_px,
            refine_edges=refine_edges,
            **sky_inputs,
        ) as sky,
        _prepare_mosaic(
            spec=sky.spec,
            destination=None,
            context=context,
            fixed_grid=True,
            refine_edges=refine_edges,
            **ground.inputs,
        ) as ground_set,
    ):
        yield sky, ground_set


@pytest.fixture(scope="module")
def sets(
    tmp_path_factory: pytest.TempPathFactory,
) -> Iterator[tuple[_PreparedMosaic, _PreparedMosaic]]:
    with _prepared(scene_project(tmp_path_factory.mktemp("scene"))) as prepared:
        yield prepared


def _assemble(raster: _RasterPlan, context: JobContext | None = None) -> tuple[FloatArray, int]:
    width, height = raster.size
    out = np.full((height, width), np.nan)
    budget = _WorkingBudget(raster.spec.working_bytes)
    for rendered in raster.tiles(width, height, budget, context or JobContext()):
        tile = rendered.tile
        out[tile.region.slices] = np.where(tile.valid, tile.pixels, np.nan)
    return out, budget.peak


def test_layered_raster_has_a_single_ridge_edge_in_every_column(
    sets: tuple[_PreparedMosaic, _PreparedMosaic],
) -> None:
    image, _ = _assemble(layered_raster(*sets))
    single = tested = 0
    for column in image.T:
        values = column[np.isfinite(column)]
        if values.size < 100:
            continue
        tested += 1
        single += int(np.count_nonzero(np.diff(np.sign(values - 15.0))) == 1)
    assert tested > 100 and single / tested > 0.95
    assert np.nanmin(image) >= SKY_LEVEL - 1e-3 and np.nanmax(image) <= GROUND_LEVEL + 1e-3


def test_alpha_view_is_the_smoothed_ground_coverage(
    sets: tuple[_PreparedMosaic, _PreparedMosaic],
) -> None:
    alpha, _ = _assemble(layered_raster(*sets, view="alpha"))
    ground, _ = _assemble(layered_raster(*sets, view="ground"))
    assert np.nanmin(alpha) >= 0 and np.nanmax(alpha) <= 1
    assert alpha[np.isfinite(ground)].max() > 0.999 and alpha[~np.isfinite(ground)].min() < 0.5


def test_sky_view_is_the_sky_layer_alone(sets: tuple[_PreparedMosaic, _PreparedMosaic]) -> None:
    sky, _ = _assemble(layered_raster(*sets, view="sky"))
    assert np.nanpercentile(sky, 99) <= SKY_LEVEL + 1e-3  # the ridge pixel blurs a little


def test_tiles_and_cancellation_and_memory(sets: tuple[_PreparedMosaic, _PreparedMosaic]) -> None:
    plan = layered_raster(*sets)
    small = replace(plan, spec=replace(plan.spec, tile_size=64, max_working_bytes=64 * 1024**2))
    whole, _ = _assemble(plan)
    tiled, peak = _assemble(small)
    assert peak <= 64 * 1024**2
    assert np.mean(np.isfinite(whole) != np.isfinite(tiled)) < 1e-4
    both = np.isfinite(whole) & np.isfinite(tiled)
    assert np.allclose(whole[both], tiled[both], atol=1e-2)
    with pytest.raises(MosaicCancelled):
        _assemble(plan, JobContext(lambda: True))


def _codes(raster: _RasterPlan) -> tuple[FloatArray, NDArray[np.uint8]]:
    width, height = raster.size
    image = np.full((height, width), np.nan)
    codes = np.zeros((height, width), dtype=np.uint8)
    budget = _WorkingBudget(raster.spec.working_bytes)
    for rendered in raster.tiles(width, height, budget, JobContext()):
        tile = rendered.tile
        image[tile.region.slices] = np.where(tile.valid, tile.pixels, np.nan)
        assert rendered.contributions is not None
        codes[tile.region.slices] = rendered.contributions
    return image, codes


def test_gap_is_filled_and_reported_where_the_ground_layer_does_not_cover(
    tmp_path: Path,
) -> None:
    project = scene_project(tmp_path, drift_deg=DRIFT_DEG)
    with _prepared(project, gap_band_px=0) as prepared:
        bare, _ = _codes(layered_raster(*prepared))
        band = gap_band_px(_placement(project), LENS.focal_px)
    assert 18 <= band <= 24  # 1.375 deg is about 12 pixels, plus the margin
    with _prepared(project, gap_band_px=band) as prepared:
        filled, codes = _codes(layered_raster(*prepared))
    gap = (codes & 4) != 0
    holes = ~np.isfinite(bare) & np.isfinite(filled)
    assert holes.any() and np.isnan(filled[(codes & 3) == 0]).all()
    assert abs(int(gap.sum()) - int(holes.sum())) <= 0.05 * holes.sum()
    # The ridge pixel of each panel blurs a little into its neighbours.
    assert np.allclose(np.median(filled[gap]), SKY_LEVEL, atol=0.1)
    assert np.mean(np.abs(filled[gap] - SKY_LEVEL) < 1.0) > 0.9
    assert 8 <= int(gap.sum(axis=0).max()) <= 14
    assert not (gap & ((codes & 2) != 0)).any()  # never where the ground layer covers


def _placement(project: MosaicProject) -> GroundLayerPlacement:
    ground = _verified_ground_inputs(project, JobContext(), project.sky_indices())
    assert ground is not None
    return ground.placement


def test_refined_labels_keep_a_single_ridge_edge(tmp_path: Path) -> None:
    project = scene_project(tmp_path)
    with _prepared(project, refine_edges=True) as prepared:
        image, _ = _assemble(layered_raster(*prepared))
    single = tested = 0
    for column in image.T:
        values = column[np.isfinite(column)]
        if values.size < 100:
            continue
        tested += 1
        single += int(np.count_nonzero(np.diff(np.sign(values - 15.0))) == 1)
    assert tested > 100 and single / tested > 0.95


def test_gap_fit_fallback_is_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from astromosaic.pipeline import horizon_gap

    monkeypatch.setattr(horizon_gap, "MIN_SAMPLES", 10**9)
    with _prepared(scene_project(tmp_path), gap_band_px=12) as (sky, ground_set):
        report = layered_raster(sky, ground_set).layers
        assert report is not None and report.gap_fit_fallback == 3


# --- S4a: a panel whose mask content cannot reach a tile is not read -------------------------


class _CountingSource:
    """A panel source that counts its tile reads."""

    def __init__(self, source: object, reads: list[Region]) -> None:
        self._source = source
        self._reads = reads

    def __getattr__(self, name: str) -> object:
        return getattr(self._source, name)

    def read_tile(self, region: Region, *, halo: int = 0) -> Tile:
        self._reads.append(region)
        return cast(PanelSource, self._source).read_tile(region, halo=halo)


def _counted(prepared: _PreparedMosaic, reads: list[Region]) -> _PreparedMosaic:
    return replace(
        prepared,
        panels=[
            replace(
                panel,
                source=cast(PanelSource, _CountingSource(panel.source, reads)),
                plain=(
                    None
                    if panel.plain is None
                    else cast(PanelSource, _CountingSource(panel.plain, reads))
                ),
            )
            for panel in prepared.panels
        ],
    )


def test_tiles_read_only_panels_whose_mask_content_reaches_them(tmp_path: Path) -> None:
    project = scene_project(tmp_path, drift_deg=DRIFT_DEG)
    band = gap_band_px(_placement(project), LENS.focal_px)
    with _prepared(project, gap_band_px=band, refine_edges=True) as (sky, ground_set):
        reads: list[Region] = []
        ground_set = _counted(ground_set, reads)
        budget = _WorkingBudget(sky.spec.working_bytes)
        width, height = sky.size
        # The ridge lies near the bottom of this grid: the top strip is far above the ground.
        above = ground_set.try_tile(Region(0, 0, width, 24), (1.0, 1.0), budget, JobContext())
        assert above is not None and not above.tile.valid.any()
        assert reads == []  # no ground panel is read for a strip its ground cannot reach
        ridge = Region(0, height - 24, width, 24)
        below = ground_set.try_tile(ridge, (1.0, 1.0), budget, JobContext())
        assert below is not None and below.tile.valid.any() and reads


def test_skipping_unreachable_panels_keeps_every_view_identical(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from astromosaic.pipeline import mosaic

    project = scene_project(tmp_path, drift_deg=DRIFT_DEG)
    band = gap_band_px(_placement(project), LENS.focal_px)
    views: tuple[LayerView, ...] = ("composite", "sky", "ground", "horizon-check", "alpha")

    def render(raster: _RasterPlan) -> tuple[FloatArray, NDArray[np.uint8]]:
        width, height = raster.size
        image = np.full((height, width), np.nan)
        codes = np.zeros((height, width), dtype=np.uint8)
        for rendered in raster.tiles(width, height, _WorkingBudget(raster.spec.working_bytes),
                                     JobContext()):
            tile = rendered.tile
            image[tile.region.slices] = np.where(tile.valid, tile.pixels, np.nan)
            if rendered.contributions is not None:
                codes[tile.region.slices] = rendered.contributions
        return image, codes

    with _prepared(project, gap_band_px=band, refine_edges=True) as prepared:
        fast = {view: render(layered_raster(*prepared, view=view)) for view in views}
        monkeypatch.setattr(mosaic, "_SKIP_UNREACHED_PANELS", False)
        slow = {view: render(layered_raster(*prepared, view=view)) for view in views}
    for view in views:
        assert np.array_equal(fast[view][0], slow[view][0], equal_nan=True), view
        assert np.array_equal(fast[view][1], slow[view][1]), view


def test_plain_coverage_render_matches_the_full_plain_validity(tmp_path: Path) -> None:
    project = scene_project(tmp_path, drift_deg=DRIFT_DEG)
    band = gap_band_px(_placement(project), LENS.focal_px)
    with _prepared(project, gap_band_px=band, refine_edges=True) as (sky, _):
        width, height = sky.size
        budget = _WorkingBudget(sky.spec.working_bytes)
        for top in range(0, height, 64):
            for left in range(0, width, 128):
                region = Region(left, top, min(128, width - left), min(64, height - top))
                full = sky.try_tile(region, (1.0, 1.0), budget, JobContext(), plain=True)
                cover = sky.try_tile(
                    region, (1.0, 1.0), budget, JobContext(), plain=True, coverage_only=True
                )
                assert full is not None and cover is not None
                assert np.array_equal(full.tile.valid, cover.tile.valid), region


def test_gap_models_fit_in_parallel_equal_the_serial_fit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from astromosaic.pipeline import mosaic
    from astromosaic.pipeline.horizon_gap import GapFilledSource

    project = scene_project(tmp_path, drift_deg=DRIFT_DEG)
    band = gap_band_px(_placement(project), LENS.focal_px)

    def models() -> list[tuple[object, ...]]:
        with _prepared(project, gap_band_px=band, refine_edges=True) as (sky, _):
            sources = [panel.source for panel in sky.panels]
            assert all(isinstance(source, GapFilledSource) for source in sources)
            fitted = [cast(GapFilledSource, source)._model for source in sources]
            return [
                (model.coefficients.tobytes(), model.sigma.tobytes(), model.fallback)
                for model in fitted
                if model is not None and model.coefficients is not None
            ]

    monkeypatch.setenv(STORE_ENV, "off")  # each run fits its own models
    monkeypatch.setattr(mosaic, "_GAP_FIT_WORKERS", 1)
    serial = models()
    assert len(serial) == 3  # every Sky + Ground panel got a fitted surface
    monkeypatch.setattr(mosaic, "_GAP_FIT_WORKERS", 4)
    assert models() == serial


def test_gap_fit_that_misses_its_share_refits_with_the_whole_budget(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A fit that fits the whole budget never fails because other fits run beside it."""
    from astromosaic.pipeline import mosaic

    project = scene_project(tmp_path, drift_deg=DRIFT_DEG)
    band = gap_band_px(_placement(project), LENS.focal_px)
    from astromosaic.pipeline.horizon_gap import fit_gap_model as fit

    full: list[int] = []

    def needs_the_whole_budget(source, mask, band_px, budget, context):  # type: ignore[no-untyped-def]
        if full and budget < full[0]:
            raise ValueError("The horizon gap fit samples exceed the configured byte budget.")
        return fit(source, mask, band_px, budget, context)

    monkeypatch.setenv(STORE_ENV, "off")  # the second run must fit again
    monkeypatch.setattr(mosaic, "fit_gap_model", needs_the_whole_budget)
    monkeypatch.setattr(mosaic, "_GAP_FIT_WORKERS", 4)
    with _prepared(project, gap_band_px=band, refine_edges=True) as (sky, _):
        full.append(sky.spec.working_bytes)
    with _prepared(project, gap_band_px=band, refine_edges=True) as (sky, _):
        assert sky.panels


def test_finished_panel_content_keeps_the_picture_and_reads_less(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from astromosaic.core.step_counts import step_counts
    from astromosaic.pipeline import mosaic

    project = scene_project(tmp_path, drift_deg=DRIFT_DEG)
    band = gap_band_px(_placement(project), LENS.focal_px)
    views: tuple[LayerView, ...] = ("composite", "sky", "ground", "alpha")

    def render() -> tuple[dict[LayerView, FloatArray], NDArray[np.uint8], int]:
        with _prepared(project, gap_band_px=band, refine_edges=True) as (sky, ground):
            images = {v: _assemble(layered_raster(sky, ground, view=v))[0] for v in views}
            _, codes = _codes(layered_raster(sky, ground))
            panels = (*sky.panels, *ground.panels)
            wide = sum(panel.source.tile_bytes(Region(0, 0, 32, 32)) for panel in panels)
        return images, codes, wide

    monkeypatch.setattr(mosaic, "_KEEP_PANEL_CONTENT", False)
    computed, computed_codes, computed_bytes = render()
    monkeypatch.setattr(mosaic, "_KEEP_PANEL_CONTENT", True)
    before = step_counts()
    finished, finished_codes, finished_bytes = render()
    steps = step_counts().since(before)
    assert steps.of("panel-labels", "computed") and steps.of("panel-fill", "computed")
    for view in views:
        assert np.array_equal(np.isnan(computed[view]), np.isnan(finished[view])), view
        assert np.nanmax(np.abs(computed[view] - finished[view])) < 1e-6 * SKY_LEVEL, view
    assert np.array_equal(computed_codes, finished_codes)
    assert finished_bytes < computed_bytes / 4
    before = step_counts()
    render()
    again = step_counts().since(before)
    assert not again.of("panel-labels", "computed") and not again.of("panel-fill", "computed")
