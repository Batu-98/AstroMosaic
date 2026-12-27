"""Smaller photo exports and the averaging of the source pixels under each output pixel."""

import json
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
import tifffile
from astropy.io import fits
from composition_scene import scene_project

from astromosaic.cli import main
from astromosaic.core import Region, Tile
from astromosaic.core.job import JobContext
from astromosaic.core.resources import WORKERS_ENV
from astromosaic.io.decode_cache import CACHE_ENV
from astromosaic.io.output_format import PhotoOptions, reduced_side
from astromosaic.photometry.photo import PhotoTone
from astromosaic.photometry.photo_settings import PhotoProfile, PhotoSettings
from astromosaic.pipeline import export_processes
from astromosaic.pipeline.composition import layered_raster
from astromosaic.pipeline.downsizing import averaged, plan_averaging, source_spacing
from astromosaic.pipeline.mosaic import (
    RenderSpec,
    _PreparedMosaic,
    _RasterPlan,
    _RenderedTile,
    _WorkingBudget,
)
from astromosaic.storage.project import (
    MosaicProject,
    _layer_sets,
    render_project_composition_photo,
    render_project_photo,
    save_project,
)

JOB = JobContext()
TONE = PhotoTone(0.3)


@pytest.fixture(scope="module")
def project(tmp_path_factory: pytest.TempPathFactory) -> MosaicProject:
    scene = scene_project(tmp_path_factory.mktemp("scene"), drift_deg=1.0, photo=True)
    return replace(scene, photo_settings=PhotoSettings(PhotoProfile("srgb")))


@pytest.fixture(scope="module")
def sets(project: MosaicProject) -> Iterator[tuple[_PreparedMosaic, _PreparedMosaic]]:
    with _layer_sets(project, JOB, photo=True, size_percent=40) as (sky, ground, _):
        yield sky, ground


def _tile(raster: _RasterPlan, region: Region, scale: float = 1.0) -> _RenderedTile:
    rendered = raster.render_tile(region, (scale, scale), _WorkingBudget(1 << 30), JOB)
    assert rendered is not None
    return rendered


def test_a_pixel_is_the_mean_of_its_samples(
    sets: tuple[_PreparedMosaic, _PreparedMosaic],
) -> None:
    plain = layered_raster(*sets)
    width, height = plain.size
    fine = _tile(plain, Region(0, 0, width * 3, height * 3), 1 / 3)
    tile = _tile(averaged(plain, 3), Region(0, 0, width, height))
    assert fine.contributions is not None and fine.ground_weight is not None
    assert tile.contributions is not None and tile.ground_weight is not None
    partial = False
    for y in range(height):
        for x in range(width):
            block = np.s_[3 * y : 3 * y + 3, 3 * x : 3 * x + 3]
            valid = fine.tile.valid[block]
            partial = partial or bool(0 < valid.sum() < 9)
            assert tile.tile.valid[y, x] == valid.any()
            assert tile.contributions[y, x] == np.bitwise_or.reduce(
                fine.contributions[block], axis=None
            )
            assert tile.ground_weight[y, x] == pytest.approx(
                fine.ground_weight[block].mean(), abs=1e-6
            )
            if valid.any():
                expected = fine.tile.pixels[block][valid].mean(axis=0, dtype=np.float64)
                np.testing.assert_allclose(tile.tile.pixels[y, x], expected, rtol=1e-6)
            else:
                assert np.isnan(tile.tile.pixels[y, x]).all()
    assert partial, "the scene needs pixels at the edge of the coverage"


def test_one_sample_keeps_the_raster(sets: tuple[_PreparedMosaic, _PreparedMosaic]) -> None:
    raster = layered_raster(*sets)
    assert averaged(raster, 1) is raster


def _factor(source: object) -> int:
    level = getattr(source, "fixed_level", None)
    return 1 if level is None else int(level.factor)


def test_a_strong_reduction_reads_the_averaged_levels(
    project: MosaicProject, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(CACHE_ENV, str(tmp_path / "cache"))
    with _layer_sets(project, JOB, photo=True, size_percent=10) as (sky, ground, _):
        plain = layered_raster(sky, ground)
        planned, samples = plan_averaging((sky, ground))
        factors = {_factor(panel.source) for prepared in planned for panel in prepared.panels}
        assert max(factors) > 1 and samples < source_spacing(sky) / 1.5
        region = Region(0, 0, *plain.size)
        fast = _tile(averaged(layered_raster(*planned), samples), region).tile
        exact = _tile(averaged(plain, 16), region).tile
        # Any tile gives the same pixels, because the level belongs to the panel.
        for part in averaged(layered_raster(*planned), samples).tiles(
            *plain.size, _WorkingBudget(1 << 30), JOB, export=True
        ):
            np.testing.assert_array_equal(
                part.tile.pixels, fast.pixels[part.tile.region.slices]
            )
        one = _tile(plain, region).tile

    def apart(tile: Tile) -> float:
        both = tile.valid & exact.valid
        assert both.sum() > 0.95 * exact.valid.sum()
        change = (tile.pixels[both] - exact.pixels[both]) / exact.pixels[both].mean()
        return float(np.sqrt(np.mean(change.astype(np.float64) ** 2)))

    # The scene is flat but for its horizon, which must keep its place.
    assert apart(fast) < 0.5 * apart(one)


def test_the_samples_follow_the_spacing_of_the_source_pixels(project: MosaicProject) -> None:
    spacings = []
    for percent in (100, 50, 20):
        with _layer_sets(project, JOB, photo=True, size_percent=percent) as (sky, ground, _):
            spacings.append(source_spacing(sky))
            planned, samples = plan_averaging((sky, ground))
            widest = max(
                source_spacing(replace(prepared, panels=[panel])) / _factor(panel.source)
                for prepared in planned
                for panel in prepared.panels
            )
            assert widest / samples < 2, "a sample reads two source pixels in a row"
            assert samples == 1 or widest / (samples - 1) > 1.5
    assert spacings[1] == pytest.approx(2 * spacings[0], rel=0.05)
    assert spacings[2] == pytest.approx(5 * spacings[0], rel=0.1)


def test_a_grid_that_does_not_shrink_writes_the_same_file(
    project: MosaicProject, tmp_path: Path
) -> None:
    with _layer_sets(project, JOB, photo=True) as (sky, ground, _):
        finer = 0.9 * project.render.scale_arcsec / max(
            source_spacing(sky), source_spacing(ground)
        )
    close = replace(
        project,
        auto_frame_preview=False,
        render=replace(project.render, scale_arcsec=finer, crop=None),
    )
    for smooth in (False, True):
        result = render_project_composition_photo(
            close, tmp_path / f"{smooth}.tif", JOB, tone=TONE, options=PhotoOptions(smooth=smooth)
        )
        assert result.samples == 1
    assert (tmp_path / "True.tif").read_bytes() == (tmp_path / "False.tif").read_bytes()


@pytest.mark.parametrize("suffix", ["tif", "png", "jpg", "fits"])
def test_several_processes_write_the_same_file(
    project: MosaicProject, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, suffix: str
) -> None:
    monkeypatch.setattr(export_processes, "MIN_PIXELS", 1)
    monkeypatch.setattr(export_processes, "available_memory_bytes", lambda: None)
    options = PhotoOptions(size_percent=40, smooth=True)
    for name, workers in (("shared", "12"), ("single", "1")):
        monkeypatch.setenv(WORKERS_ENV, workers)
        result = render_project_composition_photo(
            project, tmp_path / f"{name}.{suffix}", JobContext(split_export=True), tone=TONE,
            options=options,
        )
        assert result.samples > 1
        assert result.profile is not None and result.profile.workers == int(workers)
    shared, single = (tmp_path / f"{name}.{suffix}" for name in ("shared", "single"))
    if suffix != "fits":
        assert shared.read_bytes() == single.read_bytes()
        return
    with fits.open(shared) as a, fits.open(single) as b:
        for left, right in zip(a, b, strict=True):
            np.testing.assert_array_equal(left.data, right.data)


def test_a_small_working_budget_gives_the_same_picture(
    project: MosaicProject, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(WORKERS_ENV, "1")
    budget = _WorkingBudget(3 * 1024**2)
    with _layer_sets(project, JOB, photo=True, size_percent=50) as (sky, ground, _):
        planned, samples = plan_averaging((sky, ground))
        raster = averaged(layered_raster(*planned), samples)
        whole = _tile(raster, Region(0, 0, *raster.size))
        for part in raster.tiles(*raster.size, budget, JOB, export=True):
            np.testing.assert_array_equal(
                part.tile.pixels, whole.tile.pixels[part.tile.region.slices]
            )
    assert budget.peak <= budget.limit


def test_the_ground_weight_file_matches_and_no_renderer_draws(
    project: MosaicProject, tmp_path: Path
) -> None:
    class Unwanted:
        name = "test"

        def tiles(self, *_: object) -> Iterator[object]:
            raise AssertionError("A renderer draws one sample per pixel.")

        def close(self) -> None: ...

    options = PhotoOptions(size_percent=50, smooth=True)
    result = render_project_composition_photo(
        project, tmp_path / "photo.tif", JOB, tone=TONE, options=options,
        alpha_destination=tmp_path / "alpha.tif", renderer=Unwanted(),  # type: ignore[arg-type]
    )
    render_project_composition_photo(
        project, tmp_path / "photo.fits", JOB, tone=TONE, options=options
    )
    assert result.backend == "cpu" and result.samples > 1
    alpha = tifffile.imread(tmp_path / "alpha.tif")
    assert alpha.shape == (result.height, result.width)
    with fits.open(tmp_path / "photo.fits") as hdus:
        np.testing.assert_array_equal(hdus["GROUND_WEIGHT"].data[::-1], alpha)
        assert "averages" in str(hdus[0].header["HISTORY"])


@pytest.mark.parametrize("percent", [75, 50, 33])
def test_a_smaller_grid_keeps_the_view(percent: int) -> None:
    spec = RenderSpec(
        (40.0, 10.0), (801, 603), 60.0, 12.0, Region(101, 57, 500, 401), shift=(30.0, -14.0)
    )
    small = spec.resized(percent)
    region, crop = small.output_region(), spec.output_region()
    assert (region.width, region.height) == (
        reduced_side(crop.width, percent), reduced_side(crop.height, percent)
    )
    x, y = np.array([0.0, region.width - 1.0]), np.array([0.0, region.height - 1.0])
    longitude, latitude = small.output_wcs().pixel_to_world_values(x, y)
    back = spec.output_wcs().world_to_pixel_values(longitude, latitude)
    for got, small_pixels in zip(back, (x, y), strict=True):
        expected = (small_pixels + 0.5) * 100 / percent - 0.5
        assert np.abs(got - expected).max() < 100 / percent  # one small pixel
    assert spec.resized(100) is spec


def test_a_size_out_of_range_is_refused() -> None:
    for percent in (0, 4, 101):
        with pytest.raises(ValueError, match="photo size"):
            PhotoOptions(size_percent=percent)


def test_a_sky_photo_and_the_cli(
    project: MosaicProject, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    full = render_project_photo(project, tmp_path / "full.tif", JOB, tone=None)
    source = tmp_path / "scene.astromosaic"
    save_project(source, project)
    arguments = ["project", "export-photo", str(source), "--layer", "sky", "--json"]
    output = tmp_path / "small.tif"
    status = main([*arguments, "--output", str(output), "--size", "50", "--smooth"])
    report = json.loads(capsys.readouterr().out)
    assert status == 0, report
    assert (report["width"], report["height"]) == (full.width // 2, full.height // 2)
    assert report["size_percent"] == 50 and report["smooth"] is True and report["samples"] > 1
    assert tifffile.imread(output).shape[:2] == (full.height // 2, full.width // 2)
