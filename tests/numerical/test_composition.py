"""Two-layer composition of a Sky + Ground project: alpha, blending and the layered raster (S3)."""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from astropy.io import fits
from numpy.typing import NDArray
from scipy.ndimage import map_coordinates
from scipy.spatial.transform import Rotation

from astromosaic.alignment.ground_placement import GroundLayerPlacement, gap_band_px
from astromosaic.alignment.ground_solution import GroundPlacement, GroundSolution
from astromosaic.alignment.solution import AlignmentSolution, PanelPlacement, SolvedFrame
from astromosaic.core import Region, Tile
from astromosaic.core.job import JobContext, MosaicCancelled
from astromosaic.core.masks import FOREGROUND, MASK_EDGE, SKY, SourceMask, bounded_grid
from astromosaic.geometry.camera import LensIntrinsics
from astromosaic.pipeline.composition import (
    ALPHA_SIGMA_PX,
    blend_layers,
    ground_alpha,
    layered_raster,
)
from astromosaic.pipeline.mosaic import (
    _prepare_mosaic,
    _PreparedMosaic,
    _RasterPlan,
    _RenderedTile,
    _WorkingBudget,
)
from astromosaic.storage.project import (
    FileReference,
    MosaicProject,
    ProjectPanel,
    _verified_ground_inputs,
    _verified_inputs,
)

FloatArray = NDArray[np.float64]
LENS = LensIntrinsics(480, 320, 500.0)
SIZE = (LENS.width, LENS.height)
_WORLD = LensIntrinsics(2400, 1400, 1000.0)
_SKY_LEVEL, _GROUND_LEVEL, _RIDGE_ROW = 10.0, 20.0, 760
DRIFT_DEG = 1.375  # about 12 output pixels at 0.1144 degrees per pixel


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


# --- the layered raster on a synthetic scene -------------------------------------------------


def _rotation(yaw_deg: float) -> FloatArray:
    angles = [np.radians(yaw_deg - 10.0), np.radians(0.5 * yaw_deg / 12.0)]
    return np.asarray(Rotation.from_euler("yx", angles).as_matrix())


def _view(world: NDArray[np.float32], rotation: FloatArray) -> NDArray[np.float32]:
    y, x = np.mgrid[0 : LENS.height, 0 : LENS.width].astype(np.float64)
    rays, _ = LENS.pixels_to_rays(x.ravel(), y.ravel())
    wx, wy, _ = _WORLD.rays_to_pixels(rays @ rotation.T)
    sampled = map_coordinates(world, [wy, wx], order=1, mode="nearest")
    return np.asarray(sampled.reshape(LENS.height, LENS.width), dtype=np.float32)


def _rotvec(matrix: FloatArray) -> tuple[float, float, float]:
    values = Rotation.from_matrix(matrix).as_rotvec()
    return float(values[0]), float(values[1]), float(values[2])


def _scene_project(tmp_path: Path, drift_deg: float = 0.0) -> MosaicProject:
    rows = np.arange(_WORLD.height, dtype=np.float32)[:, None] * np.ones((1, _WORLD.width))
    ridge = (rows >= _RIDGE_ROW).astype(np.float32)
    world = np.where(ridge > 0, _GROUND_LEVEL, _SKY_LEVEL).astype(np.float32)
    columns, grid_rows = bounded_grid(SIZE, MASK_EDGE)
    panels = []
    truth = [_rotation(yaw) for yaw in (0.0, 10.0, 20.0)]
    for i, rotation in enumerate(truth):
        path = tmp_path / f"p{i}.fits"
        fits.writeto(path, _view(world, rotation), overwrite=True)
        below = _view(ridge, rotation)[
            ((np.arange(grid_rows) + 0.5) * LENS.height / grid_rows).astype(int)
        ][:, ((np.arange(columns) + 0.5) * LENS.width / columns).astype(int)]
        labels = np.where(below > 0.5, FOREGROUND, SKY).astype(np.uint8)
        panel = replace(
            ProjectPanel(FileReference.capture(path)),
            source_mask=SourceMask(SIZE, labels.tobytes()),
            mask_state="edited",
        )
        panels.append(panel.with_role("sky-ground"))
    project = MosaicProject(tuple(panels), workflow="sky-ground", assume_surface_brightness=True)
    project = replace(project, render=replace(project.render, scale_arcsec=412.0))
    frame = SolvedFrame(0, "unanchored", LENS, (), 0, 0, None, None)
    placements = tuple(PanelPlacement("unanchored", 0, _rotvec(r)) for r in truth)
    alignment = AlignmentSolution(project.alignment_sources_key(), (frame,), placements, "0.0.0")
    project = replace(project, alignment=alignment)
    true_g = np.asarray(Rotation.from_euler("xyz", [0.01, -0.02, 0.005], degrees=True).as_matrix())
    # The ground stitch of the last panel is off by ``drift_deg`` (the sky turned between exposures).
    drift = [np.eye(3), np.eye(3), Rotation.from_euler("x", drift_deg, degrees=True).as_matrix()]
    ground = GroundSolution(
        project.ground_sources_key(),
        tuple(
            GroundPlacement("placed", 0, _rotvec(true_g.T @ d @ r), 30)
            for d, r in zip(drift, truth, strict=True)
        ),
        (),
        None,
        "test",
    )
    return replace(project, ground_solution=ground)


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
    with _prepared(_scene_project(tmp_path_factory.mktemp("scene"))) as prepared:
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
    assert np.nanmin(image) >= _SKY_LEVEL - 1e-3 and np.nanmax(image) <= _GROUND_LEVEL + 1e-3


def test_alpha_view_is_the_smoothed_ground_coverage(
    sets: tuple[_PreparedMosaic, _PreparedMosaic],
) -> None:
    alpha, _ = _assemble(layered_raster(*sets, view="alpha"))
    ground, _ = _assemble(layered_raster(*sets, view="ground"))
    assert np.nanmin(alpha) >= 0 and np.nanmax(alpha) <= 1
    assert alpha[np.isfinite(ground)].max() > 0.999 and alpha[~np.isfinite(ground)].min() < 0.5


def test_sky_view_is_the_sky_layer_alone(sets: tuple[_PreparedMosaic, _PreparedMosaic]) -> None:
    sky, _ = _assemble(layered_raster(*sets, view="sky"))
    assert np.nanpercentile(sky, 99) <= _SKY_LEVEL + 1e-3  # the ridge pixel blurs a little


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
    project = _scene_project(tmp_path, drift_deg=DRIFT_DEG)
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
    assert np.allclose(np.median(filled[gap]), _SKY_LEVEL, atol=0.1)
    assert np.mean(np.abs(filled[gap] - _SKY_LEVEL) < 1.0) > 0.9
    assert 8 <= int(gap.sum(axis=0).max()) <= 14
    assert not (gap & ((codes & 2) != 0)).any()  # never where the ground layer covers


def _placement(project: MosaicProject) -> GroundLayerPlacement:
    ground = _verified_ground_inputs(project, JobContext(), project.sky_indices())
    assert ground is not None
    return ground.placement


def test_refined_labels_keep_a_single_ridge_edge(tmp_path: Path) -> None:
    project = _scene_project(tmp_path)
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
